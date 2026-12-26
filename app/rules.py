"""Business rules. REST, MCP and Genie must all call these."""
import os
from datetime import datetime, time
from math import asin, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo

SPEED_KMPH = 20  # our assumption
# Assumption: the user sits at the city centre until addresses have coordinates.
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567), "Chennai": (13.0827, 80.2707),
}
DIET_ALLOWS = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"},
               "nonveg": {"veg", "egg", "nonveg"}}

ALLERGEN_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "milk": "dairy", "butter": "dairy", "cheese": "dairy",
    "eggs": "egg", "soya": "soy", "tree_nuts": "tree_nut",
    "almond": "tree_nut", "almonds": "tree_nut", "cashew": "tree_nut",
    "cashews": "tree_nut", "walnut": "tree_nut", "walnuts": "tree_nut",
    "wheat": "gluten", "maida": "gluten", "lactose": "dairy", "paneer": "dairy",
    "ghee": "dairy", "curd": "dairy", "yogurt": "dairy", "yoghurt": "dairy",
    "cream": "dairy", "prawn": "shellfish", "prawns": "shellfish",
    "shrimp": "shellfish", "crab": "shellfish",
}
ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}

def canonical_allergen(value):
    value = str(value).strip().lower().replace(" ", "_")
    return ALLERGEN_ALIASES.get(value, value)

def normalized_allergens(values):
    out = {canonical_allergen(x) for x in (values or [])}
    if out & {"nut", "nuts"}:  # ambiguous, so block both kinds
        out |= {"tree_nut", "peanut"}
    return out


def parse_allergens(values):
    """Canonical names for user input. Unknown words raise: never drop an allergy."""
    out = set()
    for v in values or []:
        names = normalized_allergens([v])
        names.discard("nut")
        names.discard("nuts")
        if not names or not names <= ALLERGENS:
            raise ValueError(f"Unknown allergen: {v}. Supported: {', '.join(sorted(ALLERGENS))}")
        out |= names
    return out


def distance_km(a, b):
    lat1, lng1, lat2, lng2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def eta_minutes(prep, restaurant, city):
    km = distance_km((restaurant.lat, restaurant.lng), CITY_CENTRES[city])
    return round(prep + km / SPEED_KMPH * 60)


def is_open_now(restaurant, at: time | None = None):
    if at is None and os.getenv("IGNORE_OPEN_HOURS") == "1":  # demo switch
        return restaurant.is_open
    at = at or datetime.now(ZoneInfo("Asia/Kolkata")).time()
    start, end = (time.fromisoformat(x) for x in restaurant.open_hours.split("-"))
    in_hours = start <= at < end if start < end else at >= start or at < end  # past midnight
    return restaurant.is_open and in_hours


def is_safe(dish, diet, allergens):
    """Fail closed: unknown diets are never treated as permissive."""
    allowed = DIET_ALLOWS.get(diet)
    if allowed is None or dish.veg_type not in allowed:
        return False
    if diet == "jain" and not dish.jain_friendly:
        return False
    return not normalized_allergens(dish.allergens) & normalized_allergens(allergens)
