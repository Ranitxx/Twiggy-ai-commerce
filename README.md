# Twiggy + Genie

## Run (Windows)
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python -m scripts.import_data
    uvicorn app.main:app --reload

API docs: http://127.0.0.1:8000/docs · Tests: `python -m pytest`

## Assumptions
- Delivery speed 20 km/h; user located at the city centre.
- Hours are read in IST.

## Test token
    POST /api/eval/token
    {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}

Send it as `Authorization: Bearer <token>` (in /docs, click **Authorize**). Tokens last 30 days.

- One restaurant per cart.
- Upgrading from the first version: delete `twiggy.db`, then run the import again (schema changed).

## MCP server
Endpoint: `http://127.0.0.1:8000/mcp` (Streamable HTTP, stateless, bearer token).

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item` (extra, for
"make it two"), `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

**Get a token** (`POST /api/eval/token`, shown above), then in **MCP Inspector**:

    npx @modelcontextprotocol/inspector

Transport **Streamable HTTP**, URL `http://127.0.0.1:8000/mcp`, then add header
`Authorization` = `Bearer <token>` and press Connect → Tools → List Tools.

Terminal check with the real client (server running): `python -m scripts.mcp_smoke`

## Order rules (enforced in code)
- `place_order` needs a confirmation id that is valid, unexpired (5 min), unused,
  owned by the caller, and matches the current cart. Any cart change voids it.
- Totals above ₹2000 also need `confirm_high_value=true`.
- Status simulator: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED, computed
  from elapsed time. `SIM_SECONDS_PER_MINUTE` (default 3) sets the speed. Cancel only while
  PLACED or ACCEPTED.
- After pulling this version: delete `twiggy.db` and re-run the import (schema changed).


## Day 4 — Genie AI Agent

Install the added LLM dependency with `pip install -r requirements.txt`, then copy
`.env.example` to `.env` and set `OPENAI_API_KEY`. `GENIE_MODEL` defaults to
`gpt-4o-mini` and can be changed to another tool-calling Chat Completions model.

All Genie routes require the same `Authorization: Bearer <token>` used by Day 3.

- `POST /genie/chat` — JSON: `{"message":"Find spicy vegetarian food under 300 without peanuts"}`.
  Reuse the returned `conversation_id` on later messages to continue the conversation.
- `POST /genie/confirm` — JSON: `{"conversation_id":"...","confirm":true}`.
  Call only after showing the preview and receiving the user's explicit yes.
  For totals above ₹2000, also require explicit user approval and send
  `confirm_high_value: true`.

Genie has no `place_order` LLM tool. It can create a preview, but the separate
confirmation endpoint is the only Genie path that places the order. The existing
REST and MCP APIs remain available and share the same commerce services.

Example:
```bash
curl -X POST http://127.0.0.1:8000/genie/chat -H "Authorization: Bearer TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"message":"Find spicy vegetarian food under 300 without peanuts"}'
```


## Day 5 — Safety, budget, expiry and evaluations

- Diet restrictions are fail-closed in `app/rules.py`; Jain dishes must also be
  explicitly marked `jain_friendly`.
- Allergen names are normalized (for example `peanuts` → `peanut`, `almonds` →
  `tree_nut`) and the authenticated profile is always applied server-side.
- The saved profile budget is a per-dish search ceiling. A cart total above it needs
  `confirm_budget=true`; a total above ₹2000 needs `confirm_high_value=true`. Neither
  flag stands in for the other. These are approval gates, not hard spending caps.
- Genie blocks common prompt-injection/control-override attempts before any LLM or
  commerce tool call. Tool names and JSON object arguments are allowlisted; actual
  diet, allergen, budget, ownership and order rules remain in backend services.
- Order previews expire after five minutes. Genie confirmation returns HTTP 410 for
  an expired preview and clears the stale pending confirmation.
- `data/intents.json` currently contains 40 intent cases. Run the evaluation runner
  against a running server with an LLM key configured:

      python -m scripts.evaluate_intents --base-url http://127.0.0.1:8000

  Optional: `--limit 10` for a smaller smoke run, or `--output report.json`.
  The script records results in `day5-evaluation-report.json`.

Checkout API example for an over-budget cart:

    POST /orders
    {"confirmation_id":"cnf_...", "confirm_budget":true}

For a cart above ₹2000, also send `confirm_high_value: true`.

---

## Day 6 — Connected Genie frontend, live cart and deployment

Day 6 adds a responsive browser UI served by FastAPI at `/ui/` (and `/` redirects
there). It uses the existing authenticated REST endpoints; it does not duplicate
commerce or safety logic in the browser.

### Day 6 feature checklist

- **Genie chat UI:** sign-in/register screen and chat connected to `POST /genie/chat`.
  Conversation IDs are retained during the active browser session.
- **Visible tool-call trace:** Genie responses now include `tool_trace` entries for
  restaurant search, menu retrieval, cart reads/updates and order previews, including
  success/error state and a short result summary.
- **Live cart:** cart lines, quantity controls, subtotals, total and saved-budget status
  use `/cart` and `/cart/items/{dish_id}`. Cart reloads after Genie replies.
- **Order tracking:** order list and status/remaining-time refresh use `/orders`.
- **Checkout:** preview is fetched from `/orders/preview`; the full preview is shown
  before the user confirms. Existing backend budget/high-value rules remain authoritative.
- **Deployment:** Dockerfile and Docker Compose run the app with PostgreSQL. Static UI
  assets are served by the same FastAPI origin, so no separate frontend host/CORS setup
  is needed for the included deployment.

### Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env       # Windows PowerShell: Copy-Item .env.example .env
# Add OPENAI_API_KEY to .env for Genie AI responses
python -m scripts.import_data
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/ . Register a user, then chat with Genie. The existing
`/api/eval/token` endpoint remains available for automated evaluation only.

### Run with Docker Compose

```bash
cp .env.example .env
# Edit .env: set OPENAI_API_KEY and a strong POSTGRES_PASSWORD
# Update POSTGRES_PASSWORD in .env before first start.
docker compose up --build
```

Open http://localhost:8000/ . PostgreSQL data is persisted in the `twiggy_pgdata`
volume. Keep `.env` private and never commit production API keys or passwords.

### Configuration

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Enables Genie model requests; required for `/genie/chat` |
| `GENIE_MODEL` | Genie model name; defaults to `gpt-4o-mini` |
| `DATABASE_URL` | SQLAlchemy database URL; defaults to local SQLite if unset |
| `SIM_SECONDS_PER_MINUTE` | Delivery status simulator speed; defaults to 3 |
| `POSTGRES_PASSWORD` | PostgreSQL password for Compose |
| `PORT` | Published/app port; defaults to 8000 |

### API and operational notes

- API documentation: `/docs`; health check: `/health`; MCP endpoint: `/mcp`.
- The UI uses bearer-token authentication. Sign-out clears the browser's local token.
- The checkout button displays the exact preview before the final explicit confirmation.
- The frontend sends no authority for diet/allergen/budget checks: backend services remain
  the source of truth. The UI's visible trace is explanatory and not an authorization layer.
- For production, serve behind HTTPS, use a strong database password, restrict database
  network access, configure backups, and use a managed secret store for API keys.

### Verification

```bash
pip install -r requirements.txt
python -m scripts.import_data
python -m pytest -q
python -m scripts.mcp_smoke   # with the server running
```

## Upgrading (schema changed)
No migrations yet: delete `twiggy.db` (Docker: `docker compose down -v`) and import again.

## Known limitations
- MCP cannot prove that a human agreed. The server requires a fresh, single-use preview
  and explicit flags, but an AI client can set them itself; rely on the client's tool
  approval prompt. A real fix is out-of-band approval or MCP elicitation.
- The prompt-injection filter is only a tripwire. Backend rules are the protection.
- Chat allergy detection is keyword-based (English). Saved profile allergies are reliable.
- Rate limits are in memory, per process.
