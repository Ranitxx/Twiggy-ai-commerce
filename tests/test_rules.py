from datetime import time
from types import SimpleNamespace as NS
from app import rules


def dish(veg="veg", jain=False, allergens=()):
    return NS(veg_type=veg, jain_friendly=jain, allergens=list(allergens))


def test_diet_and_allergens():
    assert not rules.is_safe(dish("egg"), "veg", [])
    assert rules.is_safe(dish("egg"), "eggetarian", [])
    assert not rules.is_safe(dish(), "jain", [])
    assert not rules.is_safe(dish(allergens=["peanut"]), "nonveg", ["peanut"])


def test_hours_past_midnight():
    r = NS(is_open=True, open_hours="18:00-02:00")
    assert rules.is_open_now(r, time(1, 0))
    assert not rules.is_open_now(r, time(12, 0))


def test_allergen_aliases_fail_closed():
    assert not rules.is_safe(dish(allergens=["peanuts"]), "veg", ["peanut"])
    assert not rules.is_safe(dish(allergens=["almonds"]), "veg", ["tree_nut"])
    assert not rules.is_safe(dish(), "unknown_diet", [])
