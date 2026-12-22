"""Pydantic v2 schemas for user profile retrieval and updates."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.normalization import (
    normalize_allergens,
    normalize_city,
    normalize_diet,
    normalize_email,
)


class ProfileResponse(BaseModel):
    """User profile response.

    Monetary budget is exposed in both integer paise (`default_budget_paise`)
    and integer INR rupees (`default_budget_rupees`) for unambiguous clarity.
    """

    id: UUID
    email: str
    full_name: str | None
    diet: str
    allergens: list[str]
    city: str | None
    default_budget_paise: int | None
    default_budget_rupees: int | None
    profile_version: int
    is_eval_user: bool
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    """Explicit allowlisted fields updatable on a user's own profile."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    # Public API accepts default budget in integer INR rupees (converted to integer paise internally).
    default_budget_rupees: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, value: EmailStr | None) -> str | None:
        if value is None:
            return None
        return normalize_email(str(value))

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("diet")
    @classmethod
    def _norm_diet(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _norm_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def _norm_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            return None
        return normalize_city(value)
