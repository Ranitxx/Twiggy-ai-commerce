"""Logic shared by REST now and MCP next. The user always comes from the token."""
from sqlalchemy import delete, select, update
from sqlalchemy.orm import contains_eager
from . import rules
from .models import CartItem, Dish, Restaurant, User


class RuleError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def bump_cart_version(db, user):
    """Voids every earlier preview. Committed together with the caller's change."""
    db.execute(update(User).where(User.id == user.id)
               .values(cart_version=User.cart_version + 1))


def dish_out(d, city):
    return {"id": d.id, "name": d.name, "price": d.price, "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly, "spice_level": d.spice_level,
            "allergens": d.allergens, "rating": d.rating,
            "eta_minutes": rules.eta_minutes(d.prep_minutes, d.restaurant, city)}


def _allowed(dish, user, extra=(), veg_only=False):
    return (rules.is_safe(dish, user.diet, [*user.allergens, *extra])
            and (not veg_only or dish.veg_type == "veg"))

def _within_dish_budget(dish, user):
    return dish.price <= int(user.budget or 0)


def search(db, user, cuisine=None, veg_only=False, exclude_allergens=(), max_price=None,
           min_rating=0, max_eta=None, min_spice=0, limit=10):
    try:
        exclude_allergens = rules.parse_allergens(exclude_allergens)
    except ValueError as exc:
        raise RuleError(str(exc), 422)
    # The saved profile budget is a per-dish ceiling unless the caller requests less.
    profile_ceiling = int(user.budget or 0)
    max_price = profile_ceiling if max_price is None else min(max_price, profile_ceiling)
    q = (select(Dish).join(Dish.restaurant).options(contains_eager(Dish.restaurant))
         .where(Restaurant.city == user.city, Restaurant.rating >= min_rating,
                Dish.spice_level >= min_spice))
    if cuisine:
        q = q.where(Restaurant.cuisine.ilike(cuisine))
    if max_price is not None:
        q = q.where(Dish.price <= max_price)
    found = {}
    for d in db.scalars(q):
        r = d.restaurant
        if not rules.is_open_now(r) or not _allowed(d, user, exclude_allergens, veg_only):
            continue
        item = dish_out(d, user.city)
        if max_eta is not None and item["eta_minutes"] > max_eta:
            continue
        entry = found.setdefault(r.id, {"id": r.id, "name": r.name, "cuisine": r.cuisine,
                                        "rating": r.rating, "matches": []})
        entry["matches"].append(item)
    results = sorted(found.values(), key=lambda e: -e["rating"])[:limit]
    for e in results:
        e["matches"] = sorted(e["matches"], key=lambda m: -m["rating"])[:5]
    return results


def menu(db, user, restaurant_id):
    r = db.get(Restaurant, restaurant_id)
    if not r or r.city != user.city:
        raise RuleError("Restaurant not found in your city", 404)
    return {"id": r.id, "name": r.name, "open": rules.is_open_now(r),
            "dishes": [dish_out(d, user.city) for d in r.dishes
                       if _allowed(d, user) and _within_dish_budget(d, user)]}


def _items(db, user):
    return db.scalars(select(CartItem).where(CartItem.user_id == user.id)
                      .order_by(CartItem.dish_id)).all()


def view_cart(db, user):
    lines = []
    for item in _items(db, user):
        d = db.get(Dish, item.dish_id)
        lines.append({"dish_id": d.id, "name": d.name, "restaurant": d.restaurant.name,
                      "price": d.price, "quantity": item.quantity,
                      "subtotal": d.price * item.quantity,
                      "safe": _allowed(d, user)})  # profile may have changed
    total = sum(x["subtotal"] for x in lines)
    return {"items": lines, "total": total, "over_budget": total > user.budget,
            "needs_extra_confirmation": total > 2000,
            "budget": user.budget}


def add_item(db, user, dish_id, quantity, avoid=()):
    if not isinstance(quantity, int) or not 1 <= quantity <= 50:
        raise RuleError("Quantity must be between 1 and 50", 422)
    d = db.get(Dish, dish_id)
    if not d or d.restaurant.city != user.city:
        raise RuleError("Dish not found in your city", 404)
    if not rules.is_open_now(d.restaurant):
        raise RuleError("Restaurant is closed")
    if not _allowed(d, user, avoid):
        raise RuleError("Dish conflicts with your diet or allergens")
    if not _within_dish_budget(d, user):
        raise RuleError(f"Dish price ₹{d.price} exceeds your per-dish budget ₹{user.budget}")
    if any(db.get(Dish, i.dish_id).restaurant_id != d.restaurant_id for i in _items(db, user)):
        raise RuleError("Cart has another restaurant's food. Clear it first.")
    item = db.get(CartItem, (user.id, dish_id))
    if item:
        if item.quantity + quantity > 50:
            raise RuleError("Maximum 50 of one dish")
        item.quantity += quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    bump_cart_version(db, user)
    db.commit()
    return view_cart(db, user)


def set_quantity(db, user, dish_id, quantity, avoid=()):
    if not isinstance(quantity, int) or not 0 <= quantity <= 50:
        raise RuleError("Quantity must be between 0 and 50", 422)
    item = db.get(CartItem, (user.id, dish_id))
    if not item:
        raise RuleError("Item is not in your cart", 404)
    if quantity == 0:
        db.delete(item)
    else:
        d = db.get(Dish, dish_id)
        if quantity > item.quantity and not (
                _allowed(d, user, avoid) and _within_dish_budget(d, user)
                and d.restaurant.city == user.city
                and rules.is_open_now(d.restaurant)):
            raise RuleError("Cannot add more of this dish under your current restrictions")
        item.quantity = quantity
    bump_cart_version(db, user)
    db.commit()
    return view_cart(db, user)


def clear_cart(db, user):
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    bump_cart_version(db, user)
    db.commit()
    return view_cart(db, user)


# ---------- orders: preview -> place -> track -> cancel ----------
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from .models import Order, Preview, now

PREVIEW_TTL = timedelta(minutes=5)
HIGH_VALUE = 2000
STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def _aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops tzinfo


def _checked_cart(db, user):
    """Re-validate the cart against rules NOW. Preview and place both call this."""
    cart = view_cart(db, user)
    if not cart["items"]:
        raise RuleError("Cart is empty")
    for line in cart["items"]:
        d = db.get(Dish, line["dish_id"])
        if d.restaurant.city != user.city:
            raise RuleError(f"{line['name']} does not deliver to {user.city}. Remove it.")
        if not line["safe"]:
            raise RuleError(f"{line['name']} conflicts with your diet or allergens. Remove it.")
        if not _within_dish_budget(d, user):
            raise RuleError(f"{line['name']} exceeds your current per-dish budget. Remove it.")
        if not rules.is_open_now(d.restaurant):
            raise RuleError(f"{d.restaurant.name} is closed right now")
    return cart


def _cart_hash(cart):
    rows = [[x["dish_id"], x["quantity"], x["price"]] for x in cart["items"]]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def _cart_eta(db, user, cart):
    return max(rules.eta_minutes(db.get(Dish, x["dish_id"]).prep_minutes,
                                 db.get(Dish, x["dish_id"]).restaurant, user.city)
               for x in cart["items"])


def preview_order(db, user):
    bump_cart_version(db, user)  # first: locks the row, voids older previews
    try:
        cart = _checked_cart(db, user)
    except RuleError:
        db.rollback()
        raise
    version = db.scalar(select(User.cart_version).where(User.id == user.id))
    p = Preview(cart_version=version, id="cnf_" + secrets.token_urlsafe(16), user_id=user.id,
                cart_hash=_cart_hash(cart), total=cart["total"],
                expires_at=now() + PREVIEW_TTL)
    db.add(p)
    db.commit()
    return {"confirmation_id": p.id, "restaurant": cart["items"][0]["restaurant"],
            "items": cart["items"], "total": cart["total"],
            "eta_minutes": _cart_eta(db, user, cart),
            "expires_in_seconds": int(PREVIEW_TTL.total_seconds()),
            "over_budget": cart["over_budget"],
            "budget": user.budget,
            "requires_budget_confirmation": cart["over_budget"],
            "requires_high_value_confirmation": cart["total"] > HIGH_VALUE,
            "delivery_address": user.address}


def place_order(db, user, confirmation_id, confirm_high_value=False,
                confirm_budget=False):
    p = db.get(Preview, confirmation_id)
    if not p or p.user_id != user.id:
        raise RuleError("Invalid confirmation id. Call preview_order first.", 403)
    if p.used:
        raise RuleError("This confirmation id was already used", 403)
    if _aware(p.expires_at) < now():
        raise RuleError("Confirmation id expired. Call preview_order again.", 403)
    # Atomic claim: succeeds only if nothing changed and no newer preview exists.
    claimed = db.execute(update(User).where(User.id == user.id,
                                            User.cart_version == p.cart_version)
                         .values(cart_version=User.cart_version + 1)).rowcount
    if claimed != 1:
        db.rollback()
        raise RuleError("Cart changed or a newer preview exists. Call preview_order again.", 403)
    try:
        cart = _checked_cart(db, user)
        if _cart_hash(cart) != p.cart_hash:
            raise RuleError("Cart changed after the preview. Call preview_order again.", 403)
        if cart["total"] > HIGH_VALUE and not confirm_high_value:
            raise RuleError(f"Total is above ₹{HIGH_VALUE}. Ask the user to confirm this large "
                            "order, then call place_order with confirm_high_value=true.", 403)
        if cart["total"] > user.budget and not confirm_budget:
            raise RuleError(f"Cart total ₹{cart['total']} exceeds your budget ₹{user.budget}. "
                            "Ask the user to approve it, then set confirm_budget=true.", 403)
    except RuleError:
        db.rollback()  # a preview that only lacks approval stays usable
        raise
    p.used = True
    order = Order(user_id=user.id, total=cart["total"], restaurant_name=cart["items"][0]["restaurant"],
                  delivery_address=user.address,
                  eta_minutes=_cart_eta(db, user, cart),
                  items=[{k: x[k] for k in ("dish_id", "name", "price", "quantity")}
                         for x in cart["items"]])
    db.add(order)
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.commit()
    return track_order(db, user, order.id)


def _sim_stage_minutes(eta):
    out = max(4, round(eta * 0.6))
    return {"ACCEPTED": 1, "PREPARING": 3, "OUT_FOR_DELIVERY": out, "DELIVERED": max(out + 1, eta)}


def _refresh(db, order):
    """The simulator is lazy: status follows elapsed time, computed when read."""
    if order.status in ("CANCELLED", "DELIVERED"):
        return 0
    spm = float(os.getenv("SIM_SECONDS_PER_MINUTE", "3"))  # 1 simulated minute = 3 real seconds
    elapsed = (now() - _aware(order.created_at)).total_seconds() / spm
    stages = _sim_stage_minutes(order.eta_minutes)
    status = "PLACED"
    for name in STATUSES[1:]:
        if elapsed >= stages[name]:
            status = name
    if status != order.status:
        order.status = status
        db.commit()
    return max(0, round(order.eta_minutes - elapsed))


def _own_order(db, user, order_id):
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise RuleError("Order not found", 404)  # same answer for 'not yours'
    return order


def _order_out(order, remaining):
    return {"order_id": order.id, "status": order.status, "restaurant": order.restaurant_name,
            "items": order.items, "total": order.total,
            "delivery_address": order.delivery_address, "eta_minutes": order.eta_minutes,
            "minutes_remaining": remaining}


def track_order(db, user, order_id):
    order = _own_order(db, user, order_id)
    return _order_out(order, _refresh(db, order))


def list_orders(db, user):
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id)).all()
    return [_order_out(o, _refresh(db, o)) for o in orders]


def cancel_order(db, user, order_id):
    order = _own_order(db, user, order_id)
    _refresh(db, order)
    if order.status not in ("PLACED", "ACCEPTED"):
        raise RuleError(f"Cannot cancel: order is already {order.status}")
    order.status = "CANCELLED"
    db.commit()
    return _order_out(order, 0)
