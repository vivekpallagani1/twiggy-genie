"""Pydantic v2 schemas for order preview, trusted approvals, placement, tracking, and cancellation."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrderPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address_id: UUID | None = None


class PreviewLineItemOut(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price_paise: int
    unit_price_rupees: int
    line_total_paise: int
    line_total_rupees: int


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: list[PreviewLineItemOut]
    subtotal_paise: int
    delivery_fee_paise: int
    tax_paise: int
    discount_paise: int
    total_paise: int
    total_rupees: int
    address_snapshot: dict[str, Any]
    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    is_eta_simulated: bool = True
    requires_high_value_confirm: bool
    first_approval_status: str
    second_approval_status: str
    dietary_and_allergen_check: dict[str, Any]


class ApprovalResponse(BaseModel):
    confirmation_id: str
    status: str
    first_approval_status: str
    second_approval_status: str
    requires_high_value_confirm: bool
    ready_to_place: bool


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=8, max_length=64)


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)


class OrderItemOut(BaseModel):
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


class OrderEventOut(BaseModel):
    from_status: str | None
    to_status: str
    actor: str
    note: str | None
    created_at: datetime


class OrderOut(BaseModel):
    id: str
    user_id: UUID
    restaurant_id: str
    restaurant_name: str
    confirmation_id: str
    status: str
    subtotal_paise: int
    delivery_fee_paise: int
    tax_paise: int
    total_paise: int
    total_rupees: int
    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    is_eta_simulated: bool = True
    address_snapshot: dict[str, Any]
    cancellation_reason: str | None
    placed_at: datetime
    status_updated_at: datetime
    items: list[OrderItemOut]
    events: list[OrderEventOut]
