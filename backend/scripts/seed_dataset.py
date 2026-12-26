import json
from pathlib import Path
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.models.models import Dish, Restaurant


def seed_database(db: Session) -> tuple[int, int]:
    """Idempotently seed all restaurants and dishes from the official dataset."""
    existing_count = db.query(Restaurant).count()
    if existing_count >= 120 and db.query(Dish).count() >= 3000:
        return existing_count, db.query(Dish).count()

    dataset_dir = Path(settings.DATASET_DIR)
    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"

    with open(restaurants_path, "r", encoding="utf-8") as f:
        restaurants_data = json.load(f)

    with open(dishes_path, "r", encoding="utf-8") as f:
        dishes_data = json.load(f)

    existing_rest_ids = {r[0] for r in db.query(Restaurant.id).all()}
    new_restaurants = []
    for r in restaurants_data:
        rid = str(r.get("id", "")).strip()
        if not rid or rid in existing_rest_ids:
            continue
        new_restaurants.append(
            Restaurant(
                id=rid,
                name=str(r.get("name", "Unknown Restaurant")),
                city=str(r.get("city", "Bengaluru")),
                cuisine=str(r.get("cuisine", "Indian")),
                description=str(r.get("description", "")),
                lat=float(r.get("lat", 12.9716)),
                lng=float(r.get("lng", 77.5946)),
                rating=float(r.get("rating", 4.0)),
                open_hours=str(r.get("open_hours", "10:00-23:00")),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            )
        )
    if new_restaurants:
        db.bulk_save_objects(new_restaurants)
        db.commit()

    existing_dish_ids = {d[0] for d in db.query(Dish.id).all()}
    new_dishes = []
    for d in dishes_data:
        did = str(d.get("id", "")).strip()
        if not did or did in existing_dish_ids:
            continue
        allergens = d.get("allergens") or []
        if isinstance(allergens, str):
            allergens = [a.strip() for a in allergens.split(";") if a.strip()]
        new_dishes.append(
            Dish(
                id=did,
                restaurant_id=str(d.get("restaurant_id", "")),
                name=str(d.get("name", "Unknown Dish")),
                veg_type=str(d.get("veg_type", "veg")).lower(),
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 2)),
                allergens=[str(a).lower().strip() for a in allergens if a],
                price=int(d.get("price", 200)),
                prep_minutes=int(d.get("prep_minutes", 15)),
                rating=float(d.get("rating", 4.0)),
            )
        )
    if new_dishes:
        db.bulk_save_objects(new_dishes)
        db.commit()

    return db.query(Restaurant).count(), db.query(Dish).count()


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        r_count, d_count = seed_database(session)
        print(f"Seeded {r_count} restaurants and {d_count} dishes.")
    finally:
        session.close()
