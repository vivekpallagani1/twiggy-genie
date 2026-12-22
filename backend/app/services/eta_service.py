"""Deterministic Haversine delivery ETA simulation service (ADR-009)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.normalization import normalize_city

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True, slots=True)
class EtaBreakdown:
    distance_km: Decimal
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    is_simulated: bool = True
    disclaimer: str = "Simulated ETA based on Haversine distance and dish prep_minutes; not real-time traffic."


def validate_coordinates(lat: float, lng: float) -> None:
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        raise AppError(
            status_code=422,
            code="INVALID_COORDINATES",
            message="Coordinates out of valid geographic bounds.",
        )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    validate_coordinates(lat1, lng1)
    validate_coordinates(lat2, lng2)

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(d_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def estimate_travel_minutes(
    *,
    restaurant_lat: float,
    restaurant_lng: float,
    address_lat: float,
    address_lng: float,
    settings: Settings | None = None,
) -> tuple[Decimal, int]:
    """Compute straight-line Haversine km (rounded to 2 decimals) and simulated travel minutes."""
    cfg = settings or get_settings()
    dist = haversine_km(restaurant_lat, restaurant_lng, address_lat, address_lng)
    road_km = dist * cfg.eta_road_factor
    raw_minutes = (road_km / cfg.eta_avg_speed_kmh) * 60.0
    travel_minutes = max(cfg.eta_min_travel_minutes, math.ceil(raw_minutes))
    return Decimal(f"{dist:.2f}"), travel_minutes


def estimate_delivery_eta(
    *,
    restaurant_lat: float,
    restaurant_lng: float,
    restaurant_city: str,
    address_lat: float,
    address_lng: float,
    address_city: str,
    item_prep_minutes: list[int],
    total_qty: int,
    settings: Settings | None = None,
) -> EtaBreakdown:
    """Compute deterministic simulated ETA = multi-item prep_minutes + Haversine travel_minutes."""
    if not item_prep_minutes or total_qty < 1:
        raise AppError(
            status_code=422,
            code="CART_EMPTY",
            message="Cannot compute ETA for an empty selection.",
        )

    norm_rest_city = normalize_city(restaurant_city)
    norm_addr_city = normalize_city(address_city)
    if norm_rest_city != norm_addr_city:
        raise AppError(
            status_code=422,
            code="CITY_MISMATCH",
            message=(
                f"Restaurant city '{norm_rest_city}' does not match delivery address city "
                f"'{norm_addr_city}'."
            ),
            detail={"restaurant_city": norm_rest_city, "address_city": norm_addr_city},
        )

    distance_km, travel_minutes = estimate_travel_minutes(
        restaurant_lat=restaurant_lat,
        restaurant_lng=restaurant_lng,
        address_lat=address_lat,
        address_lng=address_lng,
        settings=settings,
    )
    prep_minutes = max(item_prep_minutes) + min(15, 2 * max(0, total_qty - 1))
    return EtaBreakdown(
        distance_km=distance_km,
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        eta_minutes=prep_minutes + travel_minutes,
    )
