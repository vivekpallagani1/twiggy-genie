"""Server-enforced tool authorization & argument hardening policy for Genie."""

from __future__ import annotations

from typing import Any

from app.agent.providers.base import ToolDeclaration
from app.core.errors import AppError

# Explicit allowlist of safe internal agent tools (unknown tools are always rejected).
ALLOWED_INTERNAL_AGENT_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "track_order",
        "cancel_order",
        "get_profile",
        "search_dishes",
        "update_cart",
        "remove_from_cart",
        "clear_cart",
        "get_order_history",
    }
)

# Never exposed to the internal LLM tool registry.
INTERNAL_LLM_BLOCKED_TOOLS: frozenset[str] = frozenset({"place_order"})

# Destructive tools require explicit user intent verified by server-side intent.py.
DESTRUCTIVE_TOOLS: frozenset[str] = frozenset({"cancel_order", "clear_cart"})

# Client-controlled identity/channel/approval fields that the LLM may never supply.
FORBIDDEN_LLM_ARGS: frozenset[str] = frozenset(
    {"user_id", "channel", "placement_channel", "approval_source", "scope", "is_eval_user"}
)

_DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def filter_authorized_tools(
    discovered_tools: list[ToolDeclaration],
    *,
    allowed_destructive_ops: tuple[str, ...],
) -> list[ToolDeclaration]:
    """Filter MCP tools down to the explicit internal allowlist permitted on this turn."""
    allowed: list[ToolDeclaration] = []
    for tool in discovered_tools:
        if tool.name in INTERNAL_LLM_BLOCKED_TOOLS:
            continue
        if tool.name not in ALLOWED_INTERNAL_AGENT_TOOLS:
            continue
        if tool.name in DESTRUCTIVE_TOOLS and tool.name not in allowed_destructive_ops:
            continue
        allowed.append(tool)
    return allowed


def validate_and_harden_tool_call(
    tool_name: str,
    raw_args: dict[str, Any],
    *,
    authorized_tool_names: set[str],
    active_constraints: dict[str, Any],
    bound_cancel_order_id: str | None = None,
) -> dict[str, Any]:
    """Reject unauthorized tools/args and re-apply persisted conversational hard constraints."""
    if tool_name not in ALLOWED_INTERNAL_AGENT_TOOLS or tool_name not in authorized_tool_names:
        raise AppError(
            status_code=403,
            code="UNAUTHORIZED_TOOL_CALL",
            message=f"Tool '{tool_name}' is not authorized for this turn.",
        )

    args = dict(raw_args or {})
    for forbidden in FORBIDDEN_LLM_ARGS:
        if forbidden in args:
            raise AppError(
                status_code=403,
                code="FORBIDDEN_TOOL_ARGUMENT",
                message=f"Argument '{forbidden}' is forbidden.",
            )

    # Bind cancel_order to user-specified order_id when provided.
    if tool_name == "cancel_order" and bound_cancel_order_id is not None:
        args["order_id"] = bound_cancel_order_id

    # Keep search result sizes bounded for token/latency efficiency while exposing pagination.
    if tool_name == "search_restaurants" and "limit" not in args:
        args["limit"] = 8
    elif tool_name == "search_dishes" and "limit" not in args:
        args["limit"] = 10
    elif tool_name == "get_menu" and "limit" not in args:
        args["limit"] = 15

    # Enforce persisted conversational constraints across search, menu, and cart tools.
    if tool_name in ("search_restaurants", "get_menu", "search_dishes", "add_to_cart"):
        if active_constraints.get("max_total_rupees") is not None:
            existing_budget = int(active_constraints["max_total_rupees"])
            proposed = args.get("max_total_rupees") or args.get("max_price_rupees")
            if tool_name == "add_to_cart":
                if proposed is None or int(proposed) > existing_budget:
                    args["max_total_rupees"] = existing_budget
            else:
                if proposed is None or int(proposed) > existing_budget:
                    args["max_price_rupees"] = existing_budget

        if active_constraints.get("max_eta_minutes") is not None and tool_name in (
            "search_restaurants",
            "search_dishes",
            "add_to_cart",
        ):
            existing_eta = int(active_constraints["max_eta_minutes"])
            proposed_eta = args.get("max_eta_minutes")
            if proposed_eta is None or int(proposed_eta) > existing_eta:
                args["max_eta_minutes"] = existing_eta

        if active_constraints.get("min_spice_level") is not None:
            existing_min = int(active_constraints["min_spice_level"])
            proposed_min = args.get("min_spice_level")
            if proposed_min is None or int(proposed_min) < existing_min:
                args["min_spice_level"] = existing_min

        if active_constraints.get("max_spice_level") is not None:
            existing_max = int(active_constraints["max_spice_level"])
            proposed_max = args.get("max_spice_level")
            if proposed_max is None or int(proposed_max) > existing_max:
                args["max_spice_level"] = existing_max

        if active_constraints.get("requested_diet") is not None:
            existing_diet = str(active_constraints["requested_diet"])
            proposed_diet = args.get("requested_diet")
            if proposed_diet is None or (
                _DIET_STRICTNESS.get(str(proposed_diet).lower(), -1)
                < _DIET_STRICTNESS.get(existing_diet, 0)
            ):
                args["requested_diet"] = existing_diet

        if active_constraints.get("extra_allergens"):
            merged_allergens = list(
                dict.fromkeys(
                    [*(args.get("extra_allergens") or []), *active_constraints["extra_allergens"]]
                )
            )
            args["extra_allergens"] = merged_allergens

    return args
