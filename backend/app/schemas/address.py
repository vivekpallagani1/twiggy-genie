"""Pydantic v2 schemas for user delivery address management."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.normalization import normalize_city


class AddressCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=80)
    address_line: str = Field(min_length=3, max_length=500)
    city: str
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_default: bool = False

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("address_line")
    @classmethod
    def _clean_line(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("address_line must be at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("city")
    @classmethod
    def _norm_city(cls, value: str) -> str:
        return normalize_city(value)

    @model_validator(mode="after")
    def _validate_coordinate_pair(self) -> "AddressCreateRequest":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Both lat and lng must be provided together, or both omitted.")
        return self


class AddressUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=80)
    address_line: str | None = Field(default=None, min_length=3, max_length=500)
    city: str | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_default: bool | None = None

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("address_line")
    @classmethod
    def _clean_line(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("address_line must be at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("city")
    @classmethod
    def _norm_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_city(value)

    @model_validator(mode="after")
    def _validate_coordinate_pair(self) -> "AddressUpdateRequest":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Both lat and lng must be provided together when updating coordinates.")
        return self


class AddressResponse(BaseModel):
    id: UUID
    label: str | None
    address_line: str
    city: str
    lat: float
    lng: float
    is_default: bool
    version: int
    created_at: datetime
    updated_at: datetime
