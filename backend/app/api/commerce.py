from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import Dish, Order, User
from app.schemas.schemas import (
    CartItemAddRequest,
    CartItemUpdateRequest,
    CartResponse,
    DishResponse,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
    RestaurantResponse,
)
from app.services.commerce import (
    _serialize_order,
    add_to_cart_service,
    cancel_order_service,
    get_cart_service,
    get_menu_service,
    place_order_service,
    preview_order_service,
    search_restaurants_service,
    track_order_service,
    update_cart_item_service,
)

router = APIRouter(tags=["commerce"])


@router.get("/api/restaurants", response_model=List[RestaurantResponse])
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    only_open: bool = True,
    limit: int = Query(default=20, le=120),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return search_restaurants_service(
        db=db,
        user=user,
        city=city,
        cuisine=cuisine,
        query=query,
        min_rating=min_rating,
        max_price=max_price,
        max_eta_minutes=max_eta_minutes,
        only_open=only_open,
        limit=limit,
    )


@router.get("/api/restaurants/{restaurant_id}/menu")
def get_restaurant_menu(
    restaurant_id: str,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    apply_user_filters: bool = True,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return get_menu_service(
            db=db,
            user=user,
            restaurant_id=restaurant_id,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            apply_user_filters=apply_user_filters,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/dishes/{dish_id}", response_model=DishResponse)
def get_dish(dish_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail=f"Dish '{dish_id}' not found.")
    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens or [],
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
    )


@router.get("/api/cart", response_model=CartResponse)
def view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_cart_service(db, user)


@router.post("/api/cart/items", response_model=CartResponse)
def add_to_cart(
    req: CartItemAddRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return add_to_cart_service(db, user, req.dish_id, req.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/api/cart/items/{dish_id}", response_model=CartResponse)
def update_cart_item(
    dish_id: str,
    req: CartItemUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return update_cart_item_service(db, user, dish_id, req.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/api/cart/items/{dish_id}", response_model=CartResponse)
def remove_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return update_cart_item_service(db, user, dish_id, 0)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/orders/preview", response_model=OrderPreviewResponse)
def preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return preview_order_service(db, user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/orders", response_model=OrderResponse)
def place_order(
    req: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return place_order_service(db, user, req.confirmation_id, req.high_value_confirmed)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/orders", response_model=List[OrderResponse])
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.query(Order).filter(Order.user_id == user.id).order_by(Order.id.desc()).all()
    return [_serialize_order(o) for o in orders]


@router.get("/api/orders/{order_id}", response_model=OrderResponse)
def track_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return track_order_service(db, user, order_id)
    except ValueError as e:
        status_code = 403 if "permission" in str(e).lower() else 404
        raise HTTPException(status_code=status_code, detail=str(e))


@router.post("/api/orders/{order_id}/cancel", response_model=OrderResponse)
def cancel_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return cancel_order_service(db, user, order_id)
    except ValueError as e:
        msg = str(e).lower()
        status_code = 403 if "permission" in msg else (404 if "not found" in msg else 400)
        raise HTTPException(status_code=status_code, detail=str(e))
