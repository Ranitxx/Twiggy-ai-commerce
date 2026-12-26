from app.db import SessionLocal
from app.models import Order, User


def token(client, **profile):
    body = {"diet": "veg", "city": "Bengaluru", "allergens": ["peanuts"], **profile}
    r = client.post("/api/eval/token", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def first_dish(client, h):
    return client.get("/restaurants", headers=h).json()[0]["matches"][0]["id"]


def test_register_and_login(client):
    body = {"email": "a@x.com", "password": "password123", "diet": "veg", "city": "Pune",
            "address": "12 MG Road"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/register", json=body).status_code == 409
    assert client.post("/auth/login", json=body).status_code == 200
    bad = {**body, "password": "wrongpassword"}
    assert client.post("/auth/login", json=bad).status_code == 401


def test_auth_required_and_bad_allergen(client):
    assert client.get("/cart").status_code == 401
    r = client.post("/api/eval/token",
                    json={"diet": "veg", "city": "Pune", "allergens": ["kiwi"]})
    assert r.status_code == 422


def test_search_respects_profile(client):
    h = token(client)
    results = client.get("/restaurants?limit=50", headers=h).json()
    assert results
    for dish in (m for r in results for m in r["matches"]):
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
    menu = client.get(f"/restaurants/{results[0]['id']}/menu", headers=h)
    assert menu.status_code == 200


def test_carts_are_isolated(client):
    a, b = token(client), token(client)
    dish = first_dish(client, a)
    cart = client.post("/cart/items", headers=a, json={"dish_id": dish, "quantity": 2}).json()
    assert cart["items"][0]["quantity"] == 2
    assert client.get("/cart", headers=b).json()["items"] == []
    assert client.put(f"/cart/items/{dish}", headers=b, json={"quantity": 0}).status_code == 404


def test_unsafe_dish_rejected(client):
    veg = token(client)
    nonveg = token(client, diet="nonveg", allergens=[])
    results = client.get("/restaurants?limit=50", headers=nonveg).json()
    meat = next(m for r in results for m in r["matches"] if m["veg_type"] == "nonveg")
    r = client.post("/cart/items", headers=veg, json={"dish_id": meat["id"]})
    assert r.status_code == 409


def test_orders_are_isolated(client):
    a, b = token(client), token(client)
    with SessionLocal() as db:
        owner = db.query(User).order_by(User.id.desc()).offset(1).first()  # user a
        order = Order(user_id=owner.id, items=[], total=0)
        db.add(order)
        db.commit()
        oid = order.id
    assert client.get(f"/orders/{oid}", headers=a).status_code == 200
    assert client.get(f"/orders/{oid}", headers=b).status_code == 404
    assert client.get("/orders", headers=b).json() == []


def test_budget_caps_search_and_rejects_overpriced_dish(client):
    h = token(client)
    results = client.get("/restaurants?limit=50", headers=h).json()
    first = next(m for r in results for m in r["matches"])
    budget = max(1, first["price"] - 1)
    client.put("/profile", headers=h, json={
        "diet": "veg", "city": "Bengaluru", "allergens": ["peanuts"],
        "budget": budget, "address": ""
    })
    capped = client.get("/restaurants?limit=50", headers=h).json()
    assert all(m["price"] <= budget for r in capped for m in r["matches"])
    rejected = client.post("/cart/items", headers=h, json={
        "dish_id": first["id"], "quantity": 1
    })
    assert rejected.status_code == 409
