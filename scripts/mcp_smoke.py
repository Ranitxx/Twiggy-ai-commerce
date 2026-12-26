"""End-to-end check with the real MCP client over HTTP.
Server must be running:  python scripts/mcp_smoke.py [base_url]"""
import asyncio
import os
import sys
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


async def main():
    token = httpx.post(f"{BASE}/api/eval/token", headers={"X-Eval-Key": os.getenv("EVAL_KEY", "")}, json={
        "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}).json()["token"]
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http, streamable_http_client(f"{BASE}/mcp", http_client=http) as streams:
        async with ClientSession(*streams[:2]) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("tools:", [t.name for t in tools.tools])

            async def call(name, **args):
                res = await session.call_tool(name, args)
                print(f"-> {name}: error={res.is_error}", str(res.structured_content)[:150])
                return res.structured_content

            found = await call("search_restaurants", limit=2)
            if not found["result"]:
                print("No restaurant is open now. Restart the server with IGNORE_OPEN_HOURS=1.")
                return
            dish = found["result"][0]["matches"][0]["id"]
            await call("add_to_cart", dish_id=dish, quantity=1)
            preview = await call("preview_order")
            order = await call("place_order", confirmation_id=preview["confirmation_id"])
            await call("track_order", order_id=order["order_id"])
            await call("place_order", confirmation_id="cnf_fake")  # must fail


asyncio.run(main())
