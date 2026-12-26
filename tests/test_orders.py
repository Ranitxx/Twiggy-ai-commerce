from datetime import timedelta
from app.db import SessionLocal
from app.models import Order, Preview, now
from .test_api import first_dish, token


def cart_with(client, h, qty=1, **kw):
    dish = first_dish(client, h)
    client.delete("/cart", headers=h)
    client.post("/cart/items", headers=h, json={"dish_id": dish, "quantity": qty})
    return dish


def test_cannot_place_without_valid_confirmation(client):
    h = token(client)
    cart_with(client, h)
    r = client.post("/orders", headers=h, json={"confirmation_id": "made-up"})
    assert r.status_code == 403
    assert client.get("/orders", headers=h).json() == []


def test_full_flow_and_single_use(client):
    h = token(client)
    cart_with(client, h)
    cid = client.post("/orders/preview", headers=h).json()["confirmation_id"]
    r = client.post("/orders", headers=h, json={"confirmation_id": cid})
    assert r.status_code == 201 and r.json()["status"] == "PLACED"
    assert client.get("/cart", headers=h).json()["items"] == []  # cart emptied
    again = client.post("/orders", headers=h, json={"confirmation_id": cid})
    assert again.status_code == 403


def test_other_users_confirmation_and_expiry(client):
    a, b = token(client), token(client)
    cart_with(client, a)
    cid = client.post("/orders/preview", headers=a).json()["confirmation_id"]
    cart_with(client, b)
    assert client.post("/orders", headers=b, json={"confirmation_id": cid}).status_code == 403
    with SessionLocal() as db:
        db.get(Preview, cid).expires_at = now() - timedelta(seconds=1)
        db.commit()
    assert client.post("/orders", headers=a, json={"confirmation_id": cid}).status_code == 403


def test_cart_change_invalidates_preview(client):
    h = token(client)
    dish = cart_with(client, h)
    cid = client.post("/orders/preview", headers=h).json()["confirmation_id"]
    client.put(f"/cart/items/{dish}", headers=h, json={"quantity": 3})
    assert client.post("/orders", headers=h, json={"confirmation_id": cid}).status_code == 403


def test_over_2000_needs_explicit_confirmation(client):
    h = token(client)
    cart_with(client, h, qty=50)
    p = client.post("/orders/preview", headers=h).json()
    assert p["requires_high_value_confirmation"]
    body = {"confirmation_id": p["confirmation_id"]}
    assert client.post("/orders", headers=h, json=body).status_code == 403
    ok = client.post("/orders", headers=h, json={**body, "confirm_high_value": True,
                                               "confirm_budget": True})
    assert ok.status_code == 201


def test_simulator_and_cancel(client):
    h = token(client)
    cart_with(client, h)
    cid = client.post("/orders/preview", headers=h).json()["confirmation_id"]
    oid = client.post("/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
    assert client.post(f"/orders/{oid}/cancel", headers=h).json()["status"] == "CANCELLED"
    assert client.post(f"/orders/{oid}/cancel", headers=h).status_code == 409

    cart_with(client, h)
    cid = client.post("/orders/preview", headers=h).json()["confirmation_id"]
    oid = client.post("/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
    with SessionLocal() as db:  # pretend an hour has passed
        db.get(Order, oid).created_at = now() - timedelta(hours=1)
        db.commit()
    done = client.get(f"/orders/{oid}", headers=h).json()
    assert done["status"] == "DELIVERED" and done["minutes_remaining"] == 0
    assert client.post(f"/orders/{oid}/cancel", headers=h).status_code == 409


def test_over_budget_requires_explicit_budget_approval(client):
    h = token(client)
    dish_id = first_dish(client, h)
    # Two units cost more than the saved budget, while each unit remains within it.
    import json
    from app.db import SessionLocal
    from app.models import Dish
    with SessionLocal() as db:
        unit_price = db.get(Dish, dish_id).price
    client.put("/profile", headers=h, json={
        "diet": "veg", "city": "Bengaluru", "allergens": ["peanuts"],
        "budget": unit_price, "address": ""
    })
    client.post("/cart/items", headers=h, json={"dish_id": dish_id, "quantity": 2})
    preview = client.post("/orders/preview", headers=h).json()
    assert preview["requires_budget_confirmation"] is True
    denied = client.post("/orders", headers=h, json={
        "confirmation_id": preview["confirmation_id"]
    })
    assert denied.status_code == 403
    approved = client.post("/orders", headers=h, json={
        "confirmation_id": preview["confirmation_id"], "confirm_budget": True
    })
    assert approved.status_code == 201
