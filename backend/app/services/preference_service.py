"""Deterministic, explainable G2 preference memory derived solely from DELIVERED orders."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.catalogue import Restaurant
from app.models.order import Order
from app.models.preference import UserPreference
from app.models.user import User
from app.schemas.preference import (
    PreferenceCuisineStat,
    PreferenceDishStat,
    PreferenceRestaurantStat,
    PreferenceSummaryResponse,
)


def _ensure_preference_row(session: Session, user_id: UUID, *, for_update: bool = False) -> UserPreference:
    stmt = select(UserPreference).where(UserPreference.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    pref = session.scalar(stmt)
    if pref is None:
        pref = UserPreference(
            user_id=user_id,
            personalization_enabled=True,
            order_count=0,
            summary_json={},
        )
        session.add(pref)
        session.flush()
    return pref


def recompute_user_preferences(
    session: Session,
    user_id: UUID,
    *,
    now: datetime | None = None,
) -> UserPreference:
    """Deterministically aggregate G2 preferences from eligible DELIVERED orders."""
    current_time = now or datetime.now(UTC)
    pref = _ensure_preference_row(session, user_id, for_update=True)

    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.user_id == user_id, Order.status == "DELIVERED")
        .order_by(Order.placed_at.desc(), Order.id.desc())
    )
    if pref.reset_at is not None:
        stmt = stmt.where(Order.placed_at > pref.reset_at)

    orders = list(session.scalars(stmt).all())
    if not orders:
        pref.order_count = 0
        pref.last_learned_order_id = None
        pref.summary_json = {
            "favorite_cuisines": [],
            "favorite_dishes": [],
            "favorite_restaurants": [],
            "typical_spice_level": None,
            "typical_item_price_paise": None,
            "typical_order_total_paise": None,
        }
        pref.updated_at = current_time
        session.flush()
        return pref

    rest_ids = {o.restaurant_id for o in orders}
    rest_rows = list(session.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all())
    cuisine_by_rest = {r.id: r.cuisine for r in rest_rows}

    cuisine_scores: dict[str, float] = defaultdict(float)
    cuisine_counts: dict[str, int] = defaultdict(int)
    rest_counts: dict[tuple[str, str], int] = defaultdict(int)
    dish_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])  # [orders, qty]

    spice_weighted_sum = 0
    spice_qty_total = 0
    item_price_sum = 0
    item_qty_total = 0
    order_total_sum = 0

    for order in orders:
        days_ago = max(0.0, (current_time - order.placed_at).total_seconds() / 86400.0)
        recency_weight = round(1.0 / (1.0 + days_ago * 0.1), 4)
        cuisine = cuisine_by_rest.get(order.restaurant_id)
        if cuisine:
            cuisine_counts[cuisine] += 1
            cuisine_scores[cuisine] += recency_weight
        rest_counts[(order.restaurant_id, order.restaurant_name_snapshot)] += 1
        order_total_sum += int(order.total_paise)

        seen_dishes_in_order: set[tuple[str, str]] = set()
        for item in order.items:
            key = (item.dish_id, item.dish_name_snapshot)
            if key not in seen_dishes_in_order:
                dish_counts[key][0] += 1
                seen_dishes_in_order.add(key)
            dish_counts[key][1] += int(item.quantity)
            spice_weighted_sum += int(item.spice_level_snapshot) * int(item.quantity)
            spice_qty_total += int(item.quantity)
            item_price_sum += int(item.line_total_paise)
            item_qty_total += int(item.quantity)

    top_cuisines = sorted(
        (
            {
                "cuisine": c,
                "order_count": cuisine_counts[c],
                "score": round(score, 3),
            }
            for c, score in cuisine_scores.items()
        ),
        key=lambda x: (-float(x["score"]), -int(x["order_count"]), str(x["cuisine"])),
    )[:5]

    top_dishes = sorted(
        (
            {
                "dish_id": did,
                "dish_name": dname,
                "order_count": counts[0],
                "total_quantity": counts[1],
            }
            for (did, dname), counts in dish_counts.items()
        ),
        key=lambda x: (-int(x["order_count"]), -int(x["total_quantity"]), str(x["dish_id"])),
    )[:5]

    top_restaurants = sorted(
        (
            {
                "restaurant_id": rid,
                "restaurant_name": rname,
                "order_count": cnt,
            }
            for (rid, rname), cnt in rest_counts.items()
        ),
        key=lambda x: (-int(x["order_count"]), str(x["restaurant_id"])),
    )[:5]

    pref.order_count = len(orders)
    pref.last_learned_order_id = orders[0].id
    pref.summary_json = {
        "favorite_cuisines": top_cuisines,
        "favorite_dishes": top_dishes,
        "favorite_restaurants": top_restaurants,
        "typical_spice_level": (
            round(spice_weighted_sum / spice_qty_total) if spice_qty_total > 0 else None
        ),
        "typical_item_price_paise": (
            int(round(item_price_sum / item_qty_total)) if item_qty_total > 0 else None
        ),
        "typical_order_total_paise": int(round(order_total_sum / len(orders))),
    }
    pref.updated_at = current_time
    session.flush()
    return pref


def _to_response(pref: UserPreference) -> PreferenceSummaryResponse:
    summary = pref.summary_json or {}
    if not pref.personalization_enabled:
        return PreferenceSummaryResponse(
            user_id=pref.user_id,
            personalization_enabled=False,
            order_count=pref.order_count,
            favorite_cuisines=[],
            favorite_dishes=[],
            favorite_restaurants=[],
            typical_spice_level=None,
            typical_item_price_paise=None,
            typical_item_price_rupees=None,
            typical_order_total_paise=None,
            typical_order_total_rupees=None,
            reset_at=pref.reset_at,
            updated_at=pref.updated_at,
        )

    item_paise = summary.get("typical_item_price_paise")
    total_paise = summary.get("typical_order_total_paise")
    return PreferenceSummaryResponse(
        user_id=pref.user_id,
        personalization_enabled=True,
        order_count=pref.order_count,
        favorite_cuisines=[
            PreferenceCuisineStat(**c) for c in summary.get("favorite_cuisines", [])
        ],
        favorite_dishes=[
            PreferenceDishStat(**d) for d in summary.get("favorite_dishes", [])
        ],
        favorite_restaurants=[
            PreferenceRestaurantStat(**r) for r in summary.get("favorite_restaurants", [])
        ],
        typical_spice_level=summary.get("typical_spice_level"),
        typical_item_price_paise=item_paise,
        typical_item_price_rupees=(int(round(item_paise / 100)) if item_paise is not None else None),
        typical_order_total_paise=total_paise,
        typical_order_total_rupees=(
            int(round(total_paise / 100)) if total_paise is not None else None
        ),
        reset_at=pref.reset_at,
        updated_at=pref.updated_at,
    )


def get_preferences(session: Session, user: User) -> PreferenceSummaryResponse:
    pref = recompute_user_preferences(session, user.id)
    session.commit()
    session.refresh(pref)
    return _to_response(pref)


def reset_preferences(session: Session, user: User) -> PreferenceSummaryResponse:
    now = datetime.now(UTC)
    pref = _ensure_preference_row(session, user.id, for_update=True)
    pref.reset_at = now
    pref.order_count = 0
    pref.last_learned_order_id = None
    pref.summary_json = {
        "favorite_cuisines": [],
        "favorite_dishes": [],
        "favorite_restaurants": [],
        "typical_spice_level": None,
        "typical_item_price_paise": None,
        "typical_order_total_paise": None,
    }
    pref.updated_at = now
    session.commit()
    session.refresh(pref)
    return _to_response(pref)


def update_preference_settings(
    session: Session, user: User, *, personalization_enabled: bool
) -> PreferenceSummaryResponse:
    pref = _ensure_preference_row(session, user.id, for_update=True)
    pref.personalization_enabled = personalization_enabled
    if personalization_enabled:
        pref = recompute_user_preferences(session, user.id)
    session.commit()
    session.refresh(pref)
    return _to_response(pref)


def get_active_ranking_signals(session: Session, user_id: UUID) -> dict[str, Any]:
    """Return bounded ranking signals only when personalization is enabled and orders exist."""
    pref = recompute_user_preferences(session, user_id)
    session.commit()
    if not pref.personalization_enabled or pref.order_count == 0:
        return {}
    summary = pref.summary_json or {}
    return {
        "order_count": pref.order_count,
        "preferred_cuisines": [c["cuisine"] for c in summary.get("favorite_cuisines", [])],
        "preferred_dish_ids": [d["dish_id"] for d in summary.get("favorite_dishes", [])],
        "typical_spice_level": summary.get("typical_spice_level"),
        "typical_order_total_paise": summary.get("typical_order_total_paise"),
    }


def build_prompt_preference_note(signals: dict[str, Any]) -> str | None:
    """Build a compact grounded LLM note only when real DELIVERED order history exists."""
    count = int(signals.get("order_count") or 0)
    if count <= 0:
        return None
    parts: list[str] = [f"Based on {count} completed DELIVERED order(s):"]
    cuisines = signals.get("preferred_cuisines") or []
    if cuisines:
        parts.append(f"frequently ordered cuisines={', '.join(cuisines[:3])}")
    spice = signals.get("typical_spice_level")
    if spice is not None:
        parts.append(f"typical spice level={spice}/5")
    parts.append(
        "Use this only as a soft tie-breaker after profile diet, allergens, availability, and explicit request constraints. Never fabricate familiarity."
    )
    return " ".join(parts)
