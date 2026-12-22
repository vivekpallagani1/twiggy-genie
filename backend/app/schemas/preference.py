"""Typed Pydantic schemas for G2 preference memory API."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PreferenceCuisineStat(BaseModel):
    cuisine: str
    order_count: int
    score: float


class PreferenceDishStat(BaseModel):
    dish_id: str
    dish_name: str
    order_count: int
    total_quantity: int


class PreferenceRestaurantStat(BaseModel):
    restaurant_id: str
    restaurant_name: str
    order_count: int


class PreferenceSummaryResponse(BaseModel):
    user_id: UUID
    personalization_enabled: bool
    order_count: int
    favorite_cuisines: list[PreferenceCuisineStat] = Field(default_factory=list)
    favorite_dishes: list[PreferenceDishStat] = Field(default_factory=list)
    favorite_restaurants: list[PreferenceRestaurantStat] = Field(default_factory=list)
    typical_spice_level: int | None = None
    typical_item_price_paise: int | None = None
    typical_item_price_rupees: int | None = None
    typical_order_total_paise: int | None = None
    typical_order_total_rupees: int | None = None
    reset_at: datetime | None = None
    updated_at: datetime
    safety_note: str = (
        "Learned preferences are soft ranking signals from DELIVERED orders only. "
        "Your profile diet, allergens, and explicit request constraints always take precedence."
    )


class PreferenceSettingsUpdateRequest(BaseModel):
    personalization_enabled: bool
