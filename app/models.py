from datetime import datetime, timezone
from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def now():
    return datetime.now(timezone.utc)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str] = mapped_column(index=True)
    description: Mapped[str]  # UNTRUSTED text: contains prompt injections
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]  # veg | egg | nonveg
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]  # 0-5
    allergens: Mapped[list] = mapped_column(JSON)
    price: Mapped[int]  # rupees
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    address: Mapped[str] = mapped_column(default="")
    city: Mapped[str]
    diet: Mapped[str]  # veg | jain | eggetarian | nonveg
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    budget: Mapped[int] = mapped_column(default=500)
    cart_version: Mapped[int] = mapped_column(default=0)  # bumps on any change


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class Preview(Base):
    __tablename__ = "previews"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # confirmation id
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    cart_hash: Mapped[str]
    total: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(default=False)
    cart_version: Mapped[int] = mapped_column(default=0)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    items: Mapped[list] = mapped_column(JSON)  # price snapshot
    total: Mapped[int]
    restaurant_name: Mapped[str] = mapped_column(default="")
    delivery_address: Mapped[str] = mapped_column(default="")
    eta_minutes: Mapped[int] = mapped_column(default=30)
    status: Mapped[str] = mapped_column(default="PLACED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class GenieConversation(Base):
    """Persisted, user-owned Genie chat context."""
    __tablename__ = "genie_conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    messages: Mapped[list] = mapped_column(JSON, default=list)
    avoid_allergens: Mapped[list] = mapped_column(JSON, default=list)  # said in chat
    pending_confirmation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
