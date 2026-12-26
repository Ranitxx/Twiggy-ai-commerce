import json
from .test_api import first_dish, token

HEADERS = {"Accept": "application/json, text/event-stream"}


def call(client, h, name, **args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": args}}
    r = client.post("/mcp", json=body, headers={**HEADERS, **h})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_mcp_requires_bearer(client):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post("/mcp", json=body, headers=HEADERS).status_code == 401
    bad = {**HEADERS, "Authorization": "Bearer nope"}
    assert client.post("/mcp", json=body, headers=bad).status_code == 401


def test_lists_tools_with_schemas(client):
    h = token(client)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    r = client.post("/mcp", json=body, headers={**HEADERS, **h}).json()
    tools = {t["name"]: t for t in r["result"]["tools"]}
    assert {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
            "place_order", "track_order", "cancel_order"} <= set(tools)
    assert all(t["inputSchema"] and t["outputSchema"] for t in tools.values())


def test_mcp_flow_and_guardrails(client):
    h = token(client)
    found = call(client, h, "search_restaurants")["structuredContent"]["result"]
    dish = found[0]["matches"][0]["id"]
    cart = call(client, h, "add_to_cart", dish_id=dish, quantity=2)["structuredContent"]
    assert cart["total"] > 0
    fake = call(client, h, "place_order", confirmation_id="cnf_fake")
    assert fake["isError"]  # never succeeds without a real confirmation id
    pv = call(client, h, "preview_order")["structuredContent"]
    order = call(client, h, "place_order",
                 confirmation_id=pv["confirmation_id"],
                 confirm_budget=pv["over_budget"])["structuredContent"]
    assert order["status"] == "PLACED"
    tracked = call(client, h, "track_order", order_id=order["order_id"])
    assert tracked["structuredContent"]["order_id"] == order["order_id"]


def test_mcp_blocks_allergen_and_isolates_users(client):
    nuts = token(client, allergens=["peanut", "dairy", "gluten", "soy", "egg", "tree_nut"])
    plain = token(client, allergens=[])
    risky = next(m for r in call(client, plain, "search_restaurants",
                 limit=20)["structuredContent"]["result"] for m in r["matches"]
                 if set(m["allergens"]) & {"peanut", "dairy", "gluten", "soy", "egg", "tree_nut"})
    r = call(client, nuts, "add_to_cart", dish_id=risky["id"])
    assert r["isError"]
    call(client, plain, "add_to_cart", dish_id=risky["id"])
    other = call(client, nuts, "view_cart")["structuredContent"]
    assert other["items"] == []
