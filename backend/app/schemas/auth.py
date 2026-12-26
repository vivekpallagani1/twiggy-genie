"""Pydantic v2 schemas for authentication and evaluation token issuance."""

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
from app.core.security import validate_password_strength


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str | None = None
    # Public API accepts default budget in integer INR rupees (converted to integer paise internally).
    default_budget_rupees: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, value: EmailStr) -> str:
        return normalize_email(str(value))

    @field_validator("password")
    @classmethod
    def _validate_pw(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("diet")
    @classmethod
    def _norm_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _norm_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def _norm_city(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_city(value)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _norm_email(cls, value: EmailStr) -> str:
        return normalize_email(str(value))


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=16, max_length=512)


class AuthUserSummary(BaseModel):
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
    is_active: bool
    created_at: datetime


class RegisterResponse(BaseModel):
    message: str
    user: AuthUserSummary


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in_seconds: int
    scope: str
    user: AuthUserSummary


class EvalTokenRequest(BaseModel):
    """Official competition contract for POST /api/eval/token."""

    model_config = ConfigDict(extra="forbid")

    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    # Budget in INR rupees per official contract; converted to integer paise internally.
    budget: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("diet")
    @classmethod
    def _norm_diet(cls, value: str) -> str:
        return normalize_diet(value)

    @field_validator("allergens")
    @classmethod
    def _norm_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def _norm_city(cls, value: str) -> str:
        return normalize_city(value)


class EvalTokenResponse(BaseModel):
    """Exact required response shape for POST /api/eval/token."""

    token: str
