"""Deterministic normalization utilities for emails, diets, cities, and allergens."""

from __future__ import annotations

from app.models.enums import DIET_VALUES

SUPPORTED_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
)

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bom": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "del": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "pune": "Pune",
    "pnq": "Pune",
    "chennai": "Chennai",
    "madras": "Chennai",
    "maa": "Chennai",
}

# Dataset city-center fallback coordinates (ADR-009)
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.96801, 77.58710),
    "Chennai": (13.06893, 80.27467),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Mumbai": (19.05897, 72.87822),
    "Pune": (18.51159, 73.87447),
}

CANONICAL_ALLERGENS: tuple[str, ...] = (
    "peanut",
    "tree_nut",
    "dairy",
    "gluten",
    "soy",
    "egg",
    "shellfish",
)

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
}


def normalize_email(email: str) -> str:
    """Normalize email addresses consistently (trim + lowercase)."""
    return email.strip().lower()


def normalize_diet(diet: str) -> str:
    """Validate and normalize diet to one of the 4 official values."""
    normalized = diet.strip().lower()
    if normalized not in DIET_VALUES:
        raise ValueError(
            f"Unsupported diet {diet!r}. Must be one of: {', '.join(DIET_VALUES)}."
        )
    return normalized


def normalize_city(city: str) -> str:
    """Normalize supported city aliases to canonical city names without inventing new cities."""
    key = " ".join(city.strip().lower().split())
    canonical = CITY_ALIASES.get(key)
    if canonical is None:
        raise ValueError(
            f"Unsupported city {city!r}. Supported cities: {', '.join(SUPPORTED_CITIES)}."
        )
    return canonical


def get_city_centroid(city: str) -> tuple[float, float]:
    """Return documented city-center (lat, lng) fallback coordinates for a supported city."""
    canonical = normalize_city(city)
    return CITY_CENTROIDS[canonical]


def normalize_allergens(allergens: list[str] | tuple[str, ...]) -> list[str]:
    """Normalize allergens to canonical dataset values, deduplicate, and reject unknowns."""
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in allergens:
        if not isinstance(raw, str):
            raise ValueError(f"Allergen entries must be strings, got {type(raw).__name__}.")
        cleaned = " ".join(raw.strip().lower().replace("-", "_").split())
        if not cleaned:
            raise ValueError("Allergen entries cannot be empty.")
        canonical = ALLERGEN_ALIASES.get(cleaned) or ALLERGEN_ALIASES.get(
            cleaned.replace("_", " ")
        )
        if canonical is None:
            raise ValueError(
                f"Unsupported allergen {raw!r}. Supported allergens: {', '.join(CANONICAL_ALLERGENS)}."
            )
        if canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized
