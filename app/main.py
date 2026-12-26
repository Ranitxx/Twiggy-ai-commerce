import hmac
import os
from contextlib import asynccontextmanager
from pydantic import BaseModel, Field
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import services
from .auth import bearer, check_password, current_user, hash_password, issue_token, revoke_token
from .limits import limit
from .db import Base, engine, get_db
from .mcp_server import mcp_asgi, mcp_starlette
from .models import GenieConversation, Preview, User, now
from . import genie
from .schemas import AddItem, Login, Profile, Register, SetQuantity

@asynccontextmanager
async def lifespan(_):
    Base.metadata.create_all(engine)
    async with mcp_starlette.router.lifespan_context(mcp_starlette):  # MCP session manager
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)

@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/ui/")


@app.exception_handler(services.RuleError)
def rule_error(request: Request, exc: services.RuleError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/auth/register", status_code=201)
def register(body: Register, request: Request, db: Session = Depends(get_db)):
    limit(f"mint:{request.client.host}", "RATE_MINT_PER_HOUR", 60, 3600)
    user = User(**body.model_dump(exclude={"password"}),
                password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Email already registered")
    return {"token": issue_token(db, user)}


@app.post("/auth/login")
def login(body: Login, request: Request, db: Session = Depends(get_db)):
    limit(f"login:{request.client.host}:{body.email}", "RATE_LOGIN_PER_5MIN", 10, 300)
    user = db.scalar(select(User).where(User.email == body.email))
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": issue_token(db, user)}


@app.post("/api/eval/token")
def eval_token(body: Profile, request: Request, db: Session = Depends(get_db),
               x_eval_key: str = Header("")):
    key = os.getenv("EVAL_KEY")
    if key and not hmac.compare_digest(x_eval_key.encode(), key.encode()):
        raise HTTPException(401, "Missing or wrong X-Eval-Key header")
    limit(f"mint:{request.client.host}", "RATE_MINT_PER_HOUR", 60, 3600)
    user = User(**body.model_dump())  # fresh user every call
    db.add(user)
    db.commit()
    return {"token": issue_token(db, user)}


@app.post("/auth/logout")
def logout(cred=Depends(bearer), user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    revoke_token(db, cred.credentials)
    return {"ok": True}


def profile_out(u):
    return {k: getattr(u, k) for k in Profile.model_fields}


@app.get("/profile")
def get_profile(user: User = Depends(current_user)):
    return profile_out(user)


@app.put("/profile")
def update_profile(body: Profile, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    for key, value in body.model_dump().items():
        setattr(user, key, value)
    services.bump_cart_version(db, user)
    db.commit()
    return profile_out(user)


@app.get("/restaurants")
def search_restaurants(
    cuisine: str | None = None, veg_only: bool = False,
    exclude_allergens: list[str] = Query([]), max_price: int | None = None,
    min_rating: float = 0, max_eta: int | None = None, min_spice: int = 0,
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    return services.search(db, user, cuisine, veg_only, exclude_allergens, max_price,
                           min_rating, max_eta, min_spice, limit)


@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    return services.menu(db, user, restaurant_id)


@app.get("/cart")
def view_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.view_cart(db, user)


@app.post("/cart/items")
def add_to_cart(body: AddItem, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return services.add_item(db, user, body.dish_id, body.quantity)


@app.put("/cart/items/{dish_id}")
def set_quantity(dish_id: str, body: SetQuantity, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    return services.set_quantity(db, user, dish_id, body.quantity)


@app.delete("/cart")
def clear_cart(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.clear_cart(db, user)


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False
    confirm_budget: bool = False


@app.post("/orders/preview")
def preview_order(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.preview_order(db, user)


@app.post("/orders", status_code=201)
def place_order(body: PlaceOrder, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return services.place_order(db, user, body.confirmation_id, body.confirm_high_value,
                                body.confirm_budget)


@app.get("/orders")
def list_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.list_orders(db, user)


@app.get("/orders/{order_id}")
def get_order(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.track_order(db, user, order_id)


@app.post("/orders/{order_id}/cancel")
def cancel_order(order_id: int, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    return services.cancel_order(db, user, order_id)


app.mount("/ui", StaticFiles(directory="app/static", html=True), name="ui")

# ---------- Genie AI agent (Day 4) ----------
class GenieMessage(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class GenieConfirmation(BaseModel):
    conversation_id: str
    confirm: bool
    confirm_high_value: bool = False
    confirm_budget: bool = False


@app.post("/genie/chat")
def genie_chat(body: GenieMessage, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    """Send a natural-language message to Genie. Conversation belongs to bearer user."""
    limit(f"genie:{user.id}", "RATE_GENIE_PER_MINUTE", 20, 60)
    limit("genie:all", "GENIE_DAILY_CAP", 500, 86400)  # protects the OpenAI bill
    return genie.chat(db, user, body.message.strip(), body.conversation_id)


@app.post("/genie/confirm")
def genie_confirm(body: GenieConfirmation, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Place only the preview explicitly confirmed by this authenticated user."""
    conv = db.get(GenieConversation, body.conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    if not body.confirm:
        conv.pending_confirmation_id = None
        db.commit()
        return {"status": "NOT_PLACED", "message": "Order cancelled by user."}
    if not conv.pending_confirmation_id:
        raise HTTPException(409, "No pending order preview. Ask Genie to preview the cart again.")
    pending = db.get(Preview, conv.pending_confirmation_id)
    if not pending or services._aware(pending.expires_at) <= now():
        conv.pending_confirmation_id = None
        db.commit()
        raise HTTPException(410, "The order preview expired. Ask Genie to create a new preview.")
    try:
        result = services.place_order(db, user, conv.pending_confirmation_id,
                                      body.confirm_high_value, body.confirm_budget)
    except services.RuleError as exc:
        # Keep a valid preview pending when the user still needs to approve its
        # budget/high-value total. Clear only previews that cannot be reused.
        message = str(exc).lower()
        if any(marker in message for marker in
               ("expired", "cart changed", "already used", "invalid confirmation")):
            conv.pending_confirmation_id = None
            db.commit()
        raise HTTPException(exc.status, str(exc))
    conv.pending_confirmation_id = None
    db.commit()
    return result


# Must stay at the very end: a "/" mount shadows any route declared after it.
app.mount("/", mcp_asgi)  # keep last: serves /mcp
