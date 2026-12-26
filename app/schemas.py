from typing import Literal
from pydantic import BaseModel, Field, field_validator
from .rules import parse_allergens

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
class Profile(BaseModel):
    diet: Diet
    city: City
    allergens: list[str] = []
    budget: int = Field(500, gt=0)
    address: str = ""

    @field_validator("city", mode="before")
    @classmethod
    def fix_city(cls, v):
        return v.strip().title() if isinstance(v, str) else v

    @field_validator("allergens")
    @classmethod
    def fix_allergens(cls, values):
        return sorted(parse_allergens(values))


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def lower(cls, v):
        return v.lower()


class Register(Profile, Login):
    address: str = Field(min_length=1, max_length=300)


class AddItem(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=1, le=50)


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0, le=50)  # 0 removes the item
