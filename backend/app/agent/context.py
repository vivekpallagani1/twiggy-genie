"""Structured multi-turn context management persisted in chat_sessions.context_json."""

from __future__ import annotations

from typing import Any

from app.agent.intent import ExtractedTurnIntent

_DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def merge_session_constraints(
    existing: dict[str, Any] | None,
    extracted: ExtractedTurnIntent,
) -> dict[str, Any]:
    """Persist and monotonically tighten active conversational constraints independently of cart."""
    merged = dict(existing or {})

    if extracted.max_total_rupees is not None:
        prev = merged.get("max_total_rupees")
        if prev is None or extracted.max_total_rupees < int(prev):
            merged["max_total_rupees"] = extracted.max_total_rupees

    if extracted.max_eta_minutes is not None:
        prev = merged.get("max_eta_minutes")
        if prev is None or extracted.max_eta_minutes < int(prev):
            merged["max_eta_minutes"] = extracted.max_eta_minutes

    if extracted.min_spice_level is not None:
        prev = merged.get("min_spice_level")
        if prev is None or extracted.min_spice_level > int(prev):
            merged["min_spice_level"] = extracted.min_spice_level

    if extracted.max_spice_level is not None:
        prev = merged.get("max_spice_level")
        if prev is None or extracted.max_spice_level < int(prev):
            merged["max_spice_level"] = extracted.max_spice_level

    if extracted.requested_diet is not None:
        prev = merged.get("requested_diet")
        if prev is None or _DIET_STRICTNESS[extracted.requested_diet] > _DIET_STRICTNESS.get(prev, 0):
            merged["requested_diet"] = extracted.requested_diet

    if extracted.extra_allergens:
        prev_list = list(merged.get("extra_allergens") or [])
        merged["extra_allergens"] = list(dict.fromkeys([*prev_list, *extracted.extra_allergens]))

    return merged
