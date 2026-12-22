"""Pydantic v2 schemas for cart mutations, persistent constraints, and snapshots."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.normalization import normalize_allergens, normalize_diet


class CartConstraintsIn(BaseModel):
    """Persistent request-specific constraints stored in carts.constraints_json."""

    model_config = ConfigDict(extra="forbid")

    max_total_rupees: int | None = Field(default=None, ge=1, le=1_000_000)
    max_total_paise: int | None = Field(default=None, ge=100, le=100_000_000)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=300)
    requested_diet: str | None = None
    extra_allergens: list[str] = Field(default_factory=list)
    min_spice_level: int | None = Field(default=None, ge=0, le=5)
    max_spice_level: int | None = Field(default=None, ge=0, le=5)
    food_requirements: str | None = Field(default=None, max_length=300)

    @field_validator("requested_diet")
    @classmethod
    def _norm_diet(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_diet(value)

    @field_validator("extra_allergens")
    @classmethod
    def _norm_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)

    @model_validator(mode="after")
    def _sync_budget_and_spice(self) -> "CartConstraintsIn":
        if self.max_total_rupees is not None and self.max_total_paise is None:
            self.max_total_paise = self.max_total_rupees * 100
        elif (
            self.max_total_rupees is not None
            and self.max_total_paise is not None
            and self.max_total_paise != self.max_total_rupees * 100
        ):
            raise ValueError("max_total_paise must equal max_total_rupees * 100 when both are set.")
        if (
            self.min_spice_level is not None
            and self.max_spice_level is not None
            and self.min_spice_level > self.max_spice_level
        ):
            raise ValueError("min_spice_level cannot exceed max_spice_level.")
        return self


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=2, max_length=10)
    quantity: int = Field(default=1, ge=1, le=50)
    address_id: UUID | None = None
    constraints: CartConstraintsIn | None = None


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=50)


class CartItemOut(BaseModel):
    id: UUID
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    quantity: int
    unit_price_paise: int
    unit_price_rupees: int
    line_total_paise: int
    line_total_rupees: int
    prep_minutes: int


class CartOut(BaseModel):
    id: UUID | None = None
    user_id: UUID
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    address_id: UUID | None = None
    status: str = "EMPTY"
    version: int = 0
    items: list[CartItemOut] = Field(default_factory=list)
    subtotal_paise: int = 0
    delivery_fee_paise: int = 0
    tax_paise: int = 0
    discount_paise: int = 0
    total_paise: int = 0
    total_rupees: int = 0
    eta_minutes: int | None = None
    distance_km: float | None = None
    is_eta_simulated: bool = True
    requires_high_value_confirm: bool = False
    constraints: dict = Field(default_factory=dict)
    safety_note: str = "Enforced against your profile diet, allergens, and restaurant availability."
    updated_at: datetime | None = None
