import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import generate_confirmation_id
from app.models.models import (
    Address,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
    User,
    UserProfile,
)
from app.services.guardrails import (
    calculate_eta_minutes,
    get_city_coords,
    has_allergen_conflict,
    is_dish_diet_compatible,
    validate_dish_for_user,
)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_user_coords_and_address(db: Session, user: User) -> Tuple[float, float, str]:
    addr = (
        db.query(Address)
        .filter(Address.user_id == user.id)
        .order_by(Address.is_default.desc(), Address.id.asc())
        .first()
    )
    if addr:
        return addr.lat, addr.lng, f"{addr.address_line}, {addr.city}"
    city = user.profile.city if user.profile else "Bengaluru"
    lat, lng = get_city_coords(city)
    return lat, lng, f"Default Address, {city}"


def _compute_cart_snapshot_hash(cart: Cart) -> str:
    payload = [
        {"dish_id": item.dish_id, "quantity": item.quantity, "unit_price": item.unit_price}
        for item in sorted(cart.items, key=lambda x: x.dish_id)
    ]
    raw = json.dumps({"restaurant_id": cart.restaurant_id, "items": payload}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _calculate_delivery_fee(subtotal: int) -> int:
    if subtotal == 0:
        return 0
    return 0 if subtotal >= 400 else 35


def search_restaurants_service(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    only_open: bool = True,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    profile: Optional[UserProfile] = user.profile
    target_city = city or (profile.city if profile else None)
    user_lat, user_lng, _ = get_user_coords_and_address(db, user)

    q = db.query(Restaurant)
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if query:
        q = q.filter(
            (Restaurant.name.ilike(f"%{query}%"))
            | (Restaurant.cuisine.ilike(f"%{query}%"))
        )
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if only_open:
        q = q.filter(Restaurant.is_open.is_(True))

    restaurants = q.order_by(Restaurant.rating.desc()).all()
    results = []
    for r in restaurants:
        # Check if restaurant has at least one eligible dish matching user's diet/allergens/max_price
        eligible_dishes = []
        for d in r.dishes:
            if profile:
                if not is_dish_diet_compatible(d, profile.diet):
                    continue
                if has_allergen_conflict(d, profile.allergens):
                    continue
            if max_price is not None and d.price > max_price:
                continue
            eligible_dishes.append(d)

        if not eligible_dishes:
            continue

        min_prep = min(d.prep_minutes for d in eligible_dishes)
        eta = calculate_eta_minutes(min_prep, r.lat, r.lng, user_lat, user_lng)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue

        results.append(
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "description": r.description,
                "lat": r.lat,
                "lng": r.lng,
                "rating": r.rating,
                "open_hours": r.open_hours,
                "is_open": r.is_open,
                "price_band": r.price_band,
                "estimated_eta_minutes": eta,
                "matching_dishes_count": len(eligible_dishes),
            }
        )
        if len(results) >= limit:
            break

    return results


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    apply_user_filters: bool = True,
) -> Dict[str, Any]:
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not restaurant:
        raise ValueError(f"Restaurant '{restaurant_id}' not found.")

    profile: Optional[UserProfile] = user.profile
    user_lat, user_lng, _ = get_user_coords_and_address(db, user)

    dishes_out = []
    for d in restaurant.dishes:
        if apply_user_filters and profile:
            if not is_dish_diet_compatible(d, profile.diet):
                continue
            if has_allergen_conflict(d, profile.allergens):
                continue
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue

        eta = calculate_eta_minutes(d.prep_minutes, restaurant.lat, restaurant.lng, user_lat, user_lng)
        dishes_out.append(
            {
                "id": d.id,
                "restaurant_id": d.restaurant_id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens or [],
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
                "estimated_eta_minutes": eta,
            }
        )

    dishes_out.sort(key=lambda x: (-x["rating"], x["price"]))
    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
            "rating": restaurant.rating,
        },
        "dishes": dishes_out,
    }


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def get_cart_service(db: Session, user: User) -> Dict[str, Any]:
    cart = _get_or_create_cart(db, user)
    user_lat, user_lng, _ = get_user_coords_and_address(db, user)

    restaurant_name = None
    max_prep = 15
    rest_lat, rest_lng = user_lat, user_lng
    if cart.restaurant_id:
        rest = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
        if rest:
            restaurant_name = rest.name
            rest_lat, rest_lng = rest.lat, rest.lng

    items_out = []
    subtotal = 0
    for item in cart.items:
        dish = item.dish
        line_total = item.unit_price * item.quantity
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        items_out.append(
            {
                "dish_id": item.dish_id,
                "dish_name": dish.name,
                "restaurant_id": dish.restaurant_id,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": dish.allergens or [],
            }
        )

    delivery_fee = _calculate_delivery_fee(subtotal)
    total = subtotal + delivery_fee
    eta = calculate_eta_minutes(max_prep, rest_lat, rest_lng, user_lat, user_lng) if items_out else 0

    return {
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": restaurant_name,
        "items": items_out,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "estimated_eta_minutes": eta,
    }


def add_to_cart_service(db: Session, user: User, dish_id: str, quantity: int = 1) -> Dict[str, Any]:
    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20.")

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise ValueError(f"Dish '{dish_id}' not found.")

    restaurant = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not restaurant:
        raise ValueError(f"Restaurant for dish '{dish_id}' not found.")

    ok, err = validate_dish_for_user(dish, restaurant, user.profile)
    if not ok:
        raise ValueError(err)

    cart = _get_or_create_cart(db, user)
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id and cart.items:
        raise ValueError(
            f"Your cart already has items from restaurant '{cart.restaurant_id}'. "
            "Please clear your cart or finish that order before adding from another restaurant."
        )

    cart.restaurant_id = dish.restaurant_id
    existing = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id).first()
    if existing:
        existing.quantity += quantity
        existing.unit_price = dish.price
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity, unit_price=dish.price))

    db.commit()
    return get_cart_service(db, user)


def update_cart_item_service(db: Session, user: User, dish_id: str, quantity: int) -> Dict[str, Any]:
    cart = _get_or_create_cart(db, user)
    item = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id).first()
    if not item:
        raise ValueError(f"Dish '{dish_id}' is not in your cart.")

    if quantity <= 0:
        db.delete(item)
    else:
        dish = item.dish
        restaurant = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
        ok, err = validate_dish_for_user(dish, restaurant, user.profile)
        if not ok:
            raise ValueError(err)
        item.quantity = quantity
        item.unit_price = dish.price

    db.commit()
    db.refresh(cart)
    if not cart.items:
        cart.restaurant_id = None
        db.commit()
    return get_cart_service(db, user)


def preview_order_service(db: Session, user: User) -> Dict[str, Any]:
    cart = _get_or_create_cart(db, user)
    if not cart.items or not cart.restaurant_id:
        raise ValueError("Your cart is empty.")

    restaurant = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
    if not restaurant:
        raise ValueError("Restaurant not found.")

    # Revalidate every item in cart
    for item in cart.items:
        ok, err = validate_dish_for_user(item.dish, restaurant, user.profile)
        if not ok:
            raise ValueError(err)

    cart_data = get_cart_service(db, user)
    _, _, delivery_address = get_user_coords_and_address(db, user)
    snapshot_hash = _compute_cart_snapshot_hash(cart)
    confirmation_id = generate_confirmation_id()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.CONFIRMATION_TTL_MINUTES)

    conf = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_snapshot_hash=snapshot_hash,
        subtotal=cart_data["subtotal"],
        delivery_fee=cart_data["delivery_fee"],
        total=cart_data["total"],
        eta_minutes=cart_data["estimated_eta_minutes"],
        expires_at=expires_at,
        used=False,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "items": cart_data["items"],
        "subtotal": cart_data["subtotal"],
        "delivery_fee": cart_data["delivery_fee"],
        "total": cart_data["total"],
        "estimated_eta_minutes": cart_data["estimated_eta_minutes"],
        "requires_high_value_confirmation": cart_data["total"] > 2000,
        "delivery_address": delivery_address,
    }


def place_order_service(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> Dict[str, Any]:
    if not confirmation_id or not confirmation_id.startswith("conf_"):
        raise ValueError("Invalid confirmation ID format.")

    conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == confirmation_id).first()
    if not conf:
        raise ValueError("Confirmation ID not found.")
    if conf.user_id != user.id:
        raise ValueError("Confirmation ID does not belong to the authenticated user.")
    if conf.used:
        raise ValueError("Confirmation ID has already been used.")
    if _as_utc(conf.expires_at) < datetime.now(timezone.utc):
        raise ValueError("Confirmation ID has expired. Please preview your order again.")

    cart = _get_or_create_cart(db, user)
    if not cart.items or not cart.restaurant_id:
        raise ValueError("Your cart is empty.")

    current_hash = _compute_cart_snapshot_hash(cart)
    if current_hash != conf.cart_snapshot_hash:
        raise ValueError("Cart was modified after preview. Please preview your order again.")

    restaurant = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
    if not restaurant:
        raise ValueError("Restaurant not found.")

    # Revalidate every item before placing order
    for item in cart.items:
        ok, err = validate_dish_for_user(item.dish, restaurant, user.profile)
        if not ok:
            raise ValueError(err)

    if conf.total > 2000 and not high_value_confirmed:
        raise ValueError(
            f"Order total (₹{conf.total}) exceeds ₹2,000. Explicit high-value confirmation is required."
        )

    _, _, delivery_address = get_user_coords_and_address(db, user)
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        subtotal=conf.subtotal,
        delivery_fee=conf.delivery_fee,
        total=conf.total,
        eta_minutes=conf.eta_minutes,
        delivery_address=delivery_address,
        confirmation_id=conf.id,
    )
    db.add(order)
    db.flush()

    for item in cart.items:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
            )
        )

    db.add(OrderStatusHistory(order_id=order.id, status="PLACED", note="Order placed by user."))
    conf.used = True

    # Clear cart
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None

    db.commit()
    db.refresh(order)
    return _serialize_order(order)


def _serialize_order(order: Order) -> Dict[str, Any]:
    return {
        "id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "items": [
            {
                "dish_id": i.dish_id,
                "dish_name": i.dish_name,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
            }
            for i in order.items
        ],
        "history": [
            {
                "status": h.status,
                "note": h.note,
                "changed_at": h.changed_at.isoformat(),
            }
            for h in order.history
        ],
    }


def track_order_service(db: Session, user: User, order_id: int) -> Dict[str, Any]:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise ValueError(f"Order #{order_id} not found.")
    if order.user_id != user.id:
        raise ValueError("You do not have permission to view this order.")
    return _serialize_order(order)


def cancel_order_service(db: Session, user: User, order_id: int) -> Dict[str, Any]:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise ValueError(f"Order #{order_id} not found.")
    if order.user_id != user.id:
        raise ValueError("You do not have permission to cancel this order.")
    if order.status not in ("PLACED", "ACCEPTED"):
        raise ValueError(f"Order #{order_id} cannot be cancelled because it is already '{order.status}'.")

    order.status = "CANCELLED"
    db.add(OrderStatusHistory(order_id=order.id, status="CANCELLED", note="Order cancelled by user."))
    db.commit()
    db.refresh(order)
    return _serialize_order(order)
