import asyncio
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.models import Order, OrderStatusHistory

ORDER_TRANSITIONS = {
    "PLACED": ("ACCEPTED", "Restaurant accepted your order."),
    "ACCEPTED": ("PREPARING", "Chef is preparing your food."),
    "PREPARING": ("OUT_FOR_DELIVERY", "Delivery partner picked up your order."),
    "OUT_FOR_DELIVERY": ("DELIVERED", "Order delivered. Enjoy your meal!"),
}


def advance_orders_once(db: Session) -> int:
    active_orders = (
        db.query(Order)
        .filter(Order.status.in_(list(ORDER_TRANSITIONS.keys())))
        .all()
    )
    updated = 0
    for order in active_orders:
        next_status, note = ORDER_TRANSITIONS[order.status]
        order.status = next_status
        order.updated_at = datetime.now(timezone.utc)
        db.add(OrderStatusHistory(order_id=order.id, status=next_status, note=note))
        updated += 1
    if updated:
        db.commit()
    return updated


async def order_simulator_loop():
    while True:
        await asyncio.sleep(settings.ORDER_SIMULATOR_INTERVAL_SECONDS)
        db = SessionLocal()
        try:
            advance_orders_once(db)
        except Exception:
            db.rollback()
        finally:
            db.close()
