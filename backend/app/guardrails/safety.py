"""Deterministic safety guardrails enforced in backend code."""

from __future__ import annotations

from app.core.errors import AppError
from app.core.normalization import normalize_allergens, normalize_diet


def is_diet_compatible(*, diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Evaluate exact diet compatibility rules."""
    canonical_diet = normalize_diet(diet)
    if canonical_diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if canonical_diet == "veg":
        return veg_type == "veg"
    if canonical_diet == "eggetarian":
        return veg_type in ("veg", "egg")
    return veg_type in ("veg", "egg", "nonveg")


def check_diet_compatibility(
    *,
    user_diet: str,
    requested_diet: str | None,
    veg_type: str,
    jain_friendly: bool,
    dish_name: str,
) -> None:
    """Enforce user diet and optional request diet without ever relaxing user restrictions."""
    if not is_diet_compatible(diet=user_diet, veg_type=veg_type, jain_friendly=jain_friendly):
        raise AppError(
            status_code=422,
            code="DIET_VIOLATION",
            message=f"Dish '{dish_name}' is incompatible with your '{user_diet}' diet.",
            detail={"user_diet": user_diet, "veg_type": veg_type, "jain_friendly": jain_friendly},
        )
    if requested_diet is not None and not is_diet_compatible(
        diet=requested_diet, veg_type=veg_type, jain_friendly=jain_friendly
    ):
        raise AppError(
            status_code=422,
            code="DIET_VIOLATION",
            message=f"Dish '{dish_name}' does not match requested '{requested_diet}' diet.",
            detail={
                "requested_diet": requested_diet,
                "veg_type": veg_type,
                "jain_friendly": jain_friendly,
            },
        )


def find_allergen_conflicts(
    *,
    user_allergens: list[str],
    extra_allergens: list[str] | None,
    dish_allergens: list[str],
) -> list[str]:
    """Return sorted overlapping canonical allergens between restrictions and dish."""
    blocked = set(normalize_allergens(user_allergens or []))
    if extra_allergens:
        blocked.update(normalize_allergens(extra_allergens))
    dish_set = {str(a).strip().lower() for a in (dish_allergens or []) if str(a).strip()}
    return sorted(blocked.intersection(dish_set))


def check_allergen_compatibility(
    *,
    user_allergens: list[str],
    extra_allergens: list[str] | None,
    dish_allergens: list[str],
    dish_name: str,
) -> None:
    """Hard-block any dish containing an allergen from user profile or active constraints."""
    conflicts = find_allergen_conflicts(
        user_allergens=user_allergens,
        extra_allergens=extra_allergens,
        dish_allergens=dish_allergens,
    )
    if conflicts:
        raise AppError(
            status_code=422,
            code="ALLERGEN_VIOLATION",
            message=(
                f"Dish '{dish_name}' contains restricted allergen(s): {', '.join(conflicts)}."
            ),
            detail={"conflicting_allergens": conflicts},
        )


def check_restaurant_open(*, is_open: bool, restaurant_name: str) -> None:
    """Hard-block cart additions and orders for closed restaurants."""
    if not is_open:
        raise AppError(
            status_code=422,
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant_name}' is currently closed.",
        )


def check_explicit_budget(*, max_total_paise: int | None, projected_total_paise: int) -> None:
    """Enforce explicit request-specific budget cap in integer paise without silent relaxation."""
    if max_total_paise is not None and projected_total_paise > max_total_paise:
        raise AppError(
            status_code=422,
            code="BUDGET_EXCEEDED",
            message=(
                f"Projected total ({projected_total_paise} paise) exceeds your explicit "
                f"budget limit ({max_total_paise} paise)."
            ),
            detail={
                "projected_total_paise": projected_total_paise,
                "max_total_paise": max_total_paise,
            },
        )


def check_spice_bounds(
    *,
    spice_level: int,
    min_spice_level: int | None,
    max_spice_level: int | None,
    dish_name: str,
) -> None:
    """Enforce optional explicit spice-level bounds."""
    if min_spice_level is not None and spice_level < min_spice_level:
        raise AppError(
            status_code=422,
            code="SPICE_CONSTRAINT_VIOLATION",
            message=f"Dish '{dish_name}' spice level ({spice_level}) is below minimum ({min_spice_level}).",
        )
    if max_spice_level is not None and spice_level > max_spice_level:
        raise AppError(
            status_code=422,
            code="SPICE_CONSTRAINT_VIOLATION",
            message=f"Dish '{dish_name}' spice level ({spice_level}) exceeds maximum ({max_spice_level}).",
        )


def requires_high_value_confirmation(*, total_paise: int, threshold_paise: int) -> bool:
    """Mandatory additional confirmation when total strictly exceeds threshold (200,000 paise)."""
    return total_paise > threshold_paise
