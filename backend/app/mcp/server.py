from contextvars import ContextVar
from typing import Any, Dict, Optional

from mcp.server.mcpserver import MCPServer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.models.models import User
from app.services.commerce import (
    add_to_cart_service,
    cancel_order_service,
    get_cart_service,
    get_menu_service,
    place_order_service,
    preview_order_service,
    search_restaurants_service,
    track_order_service,
)

# ContextVar to pass the authenticated user_id into MCP tool calls
current_mcp_user_id: ContextVar[Optional[int]] = ContextVar("current_mcp_user_id", default=None)

mcp = MCPServer("Twiggy Genie MCP")


class MCPBearerAuthMiddleware(BaseHTTPMiddleware):
    """Enforces Bearer token authentication on the /mcp endpoint."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path.startswith("/mcp"):
            auth_header = request.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                return JSONResponse(
                    {"error": "Missing or invalid Authorization Bearer token"},
                    status_code=401,
                )
            token = auth_header.split(" ", 1)[1].strip()
            user_id = decode_access_token(token)
            if user_id is None:
                return JSONResponse(
                    {"error": "Invalid or expired Bearer token"},
                    status_code=401,
                )
            db = SessionLocal()
            try:
                user = db.query(User).filter(User.id == user_id).first()
                if not user:
                    return JSONResponse({"error": "Authenticated user not found"}, status_code=401)
            finally:
                db.close()

            token_ctx = current_mcp_user_id.set(user_id)
            try:
                return await call_next(request)
            finally:
                current_mcp_user_id.reset(token_ctx)
        return await call_next(request)


def _get_mcp_user(db) -> User:
    user_id = current_mcp_user_id.get()
    if user_id is None:
        raise ValueError("Authentication required.")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise ValueError("Authenticated user not found.")
    return user


@mcp.tool()
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    limit: int = 10,
) -> Dict[str, Any]:
    """Search open restaurants matching user dietary/allergen preferences, city, cuisine, budget, rating, and ETA."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        results = search_restaurants_service(
            db=db,
            user=user,
            city=city,
            cuisine=cuisine,
            query=query,
            min_rating=min_rating,
            max_price=max_price,
            max_eta_minutes=max_eta_minutes,
            only_open=True,
            limit=limit,
        )
        return {"restaurants": results, "count": len(results)}
    finally:
        db.close()


@mcp.tool()
def get_menu(
    restaurant_id: str,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve a restaurant's menu filtered by the user's diet, allergens, price, and spice level."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return get_menu_service(
            db=db,
            user=user,
            restaurant_id=restaurant_id,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            apply_user_filters=True,
        )
    finally:
        db.close()


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> Dict[str, Any]:
    """Add an eligible dish to the authenticated user's cart after validating diet, allergens, and restaurant status."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return add_to_cart_service(db=db, user=user, dish_id=dish_id, quantity=quantity)
    finally:
        db.close()


@mcp.tool()
def view_cart() -> Dict[str, Any]:
    """View the authenticated user's current cart, subtotal, delivery fee, total, and estimated ETA."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return get_cart_service(db=db, user=user)
    finally:
        db.close()


@mcp.tool()
def preview_order() -> Dict[str, Any]:
    """Validate the cart and generate a single-use, time-limited, user-bound confirmation_id for order placement."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return preview_order_service(db=db, user=user)
    except ValueError as e:
        return {"error": str(e)}
    finally:
        db.close()


@mcp.tool()
def place_order(confirmation_id: str, high_value_confirmed: bool = False) -> Dict[str, Any]:
    """Place an order using a valid confirmation_id from preview_order. Never bypasses confirmation validation."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return place_order_service(
            db=db,
            user=user,
            confirmation_id=confirmation_id,
            high_value_confirmed=high_value_confirmed,
        )
    except ValueError as e:
        return {"error": str(e)}
    finally:
        db.close()


@mcp.tool()
def track_order(order_id: int) -> Dict[str, Any]:
    """Track the current status and status history of an order owned by the authenticated user."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return track_order_service(db=db, user=user, order_id=order_id)
    except ValueError as e:
        return {"error": str(e)}
    finally:
        db.close()


@mcp.tool()
def cancel_order(order_id: int) -> Dict[str, Any]:
    """Cancel an eligible order (PLACED or ACCEPTED) owned by the authenticated user."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        return cancel_order_service(db=db, user=user, order_id=order_id)
    except ValueError as e:
        return {"error": str(e)}
    finally:
        db.close()
