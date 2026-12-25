"""Pydantic v2 allowlisted schemas for catalogue search and menu responses."""

from __future__ import annotations

from pydantic import BaseModel


class RestaurantOut(BaseModel):
    """Strict allowlisted restaurant projection (excludes untrusted description_raw)."""

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    safe_summary: str
    estimated_eta_minutes: int | None = None
    distance_km: float | None = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_rupees: int
    price_paise: int
    prep_minutes: int
    rating: float
    safety_note: str


class RestaurantSearchResponse(BaseModel):
    items: list[RestaurantOut]
    total: int
    limit: int
    offset: int
    has_more: bool = False
    next_offset: int | None = None


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    items: list[DishOut]
    total: int
    limit: int
    offset: int
    has_more: bool = False
    next_offset: int | None = None


class DishSearchResponse(BaseModel):
    items: list[DishOut]
    total: int
    limit: int
    offset: int
    has_more: bool = False
    next_offset: int | None = None
