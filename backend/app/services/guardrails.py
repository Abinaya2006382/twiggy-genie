import math
from typing import Iterable, List, Optional, Tuple
from app.models.models import Dish, Restaurant, UserProfile

CITY_CENTERS = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "peanut": "peanut",
    "groundnut": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "almond": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "paneer": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "egg": "egg",
    "eggs": "egg",
    "sesame": "sesame",
}


def normalize_allergen(name: str) -> str:
    cleaned = name.strip().lower().replace(" ", "_")
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def get_city_coords(city: str) -> Tuple[float, float]:
    return CITY_CENTERS.get(city.strip().lower(), (12.9716, 77.5946))


def calculate_distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calculate_eta_minutes(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: float,
    user_lng: float,
) -> int:
    dist_km = calculate_distance_km(rest_lat, rest_lng, user_lat, user_lng)
    travel_minutes = max(5, round(dist_km * 3.5))
    return prep_minutes + travel_minutes


def is_dish_diet_compatible(dish: Dish, diet: str) -> bool:
    d = (diet or "veg").lower().strip()
    v = (dish.veg_type or "").lower().strip()
    if d == "jain":
        return bool(dish.jain_friendly)
    if d == "veg":
        return v == "veg"
    if d == "eggetarian":
        return v in ("veg", "egg")
    if d == "nonveg":
        return v in ("veg", "egg", "nonveg")
    return False


def has_allergen_conflict(dish: Dish, user_allergens: Optional[Iterable[str]]) -> bool:
    if not user_allergens:
        return False
    if dish.allergens is None:
        # Fail safely if allergen metadata is missing
        return True
    normalized_user = {normalize_allergen(a) for a in user_allergens if a}
    if not normalized_user:
        return False
    normalized_dish = {normalize_allergen(a) for a in dish.allergens if a}
    if normalized_user & normalized_dish:
        return True

    # Also check dish name for obvious allergen keywords
    dish_name_lower = (dish.name or "").lower()
    for raw_alias, canonical in ALLERGEN_ALIASES.items():
        if canonical in normalized_user and raw_alias in dish_name_lower:
            return True
    return False


def validate_dish_for_user(
    dish: Dish,
    restaurant: Restaurant,
    profile: Optional[UserProfile],
) -> Tuple[bool, Optional[str]]:
    if not restaurant.is_open:
        return False, f"Restaurant '{restaurant.name}' is currently closed."
    if profile:
        if not is_dish_diet_compatible(dish, profile.diet):
            return False, f"Dish '{dish.name}' is not compatible with your '{profile.diet}' diet."
        if has_allergen_conflict(dish, profile.allergens):
            return False, f"Dish '{dish.name}' contains or may contain an allergen from your profile."
    return True, None
