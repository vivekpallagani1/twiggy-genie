"""Allowlist-first catalogue projections preventing indirect prompt injection."""

from __future__ import annotations

from typing import Any

from app.models.catalogue import Dish, Restaurant
from app.scripts.validate_dataset import detect_suspected_injection

# Strictly allowlisted fields exposed from restaurant records; description_raw is NEVER exposed.
ALLOWLISTED_RESTAURANT_FIELDS = (
    "id",
    "name",
    "city",
    "cuisine",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
)


def build_safe_restaurant_summary(restaurant: Restaurant) -> str:
    """Generate a deterministic, injection-free summary solely from structured fields."""
    status_label = "Open" if restaurant.is_open else "Closed"
    price_tier = "₹" * max(1, min(4, int(restaurant.price_band)))
    return (
        f"{restaurant.name} — {restaurant.cuisine} in {restaurant.city} "
        f"(Rating {float(restaurant.rating):.1f}, {price_tier}, {status_label}, Hours {restaurant.open_hours})"
    )


def project_restaurant_dict(
    restaurant: Restaurant,
    *,
    estimated_eta_minutes: int | None = None,
    distance_km: float | None = None,
) -> dict[str, Any]:
    """Return an allowlisted restaurant projection excluding untrusted description_raw."""
    data: dict[str, Any] = {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "lat": restaurant.lat,
        "lng": restaurant.lng,
        "rating": float(restaurant.rating),
        "open_hours": restaurant.open_hours,
        "is_open": restaurant.is_open,
        "price_band": restaurant.price_band,
        "safe_summary": build_safe_restaurant_summary(restaurant),
    }
    if estimated_eta_minutes is not None:
        data["estimated_eta_minutes"] = estimated_eta_minutes
    if distance_km is not None:
        data["distance_km"] = distance_km
    return data


def project_dish_dict(dish: Dish) -> dict[str, Any]:
    """Return an allowlisted dish projection with both integer paise and integer rupees."""
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "price_rupees": dish.price_rupees,
        "price_paise": dish.price_paise,
        "prep_minutes": dish.prep_minutes,
        "rating": float(dish.rating),
        "safety_note": "Dataset-declared attributes only; verify with restaurant for severe allergies.",
    }


__all__ = [
    "ALLOWLISTED_RESTAURANT_FIELDS",
    "build_safe_restaurant_summary",
    "detect_suspected_injection",
    "project_dish_dict",
    "project_restaurant_dict",
]
