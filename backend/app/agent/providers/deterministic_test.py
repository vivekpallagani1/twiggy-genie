"""Deterministic test-only LLM provider for reproducible CI & Playwright browser E2E."""

from __future__ import annotations

import json
from typing import Any

from app.agent.providers.base import (
    ProviderResponse,
    ProviderUsage,
    ToolCallRequest,
    ToolDeclaration,
)


class DeterministicTestProvider:
    """Reproducible tool-calling provider for CI/E2E (never allowed in staging/production)."""

    async def generate(
        self,
        *,
        system_instruction: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDeclaration],
        timeout_seconds: int,
    ) -> ProviderResponse:
        del system_instruction, tools, timeout_seconds
        # Inspect trailing tool results in current turn
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        last_user = next(
            (str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        lower_user = last_user.lower()

        # Turn 2: "make it two" -> view_cart -> update_cart -> preview_order
        if "make it two" in lower_user or "quantity" in lower_user:
            if not tool_msgs or tool_msgs[-1].get("name") not in {"view_cart", "update_cart", "preview_order"}:
                return ProviderResponse(
                    text="",
                    tool_calls=[ToolCallRequest(id="tc-view", name="view_cart", arguments={})],
                    usage=ProviderUsage(model="deterministic-test"),
                )
            last_tool = tool_msgs[-1]
            if last_tool.get("name") == "view_cart":
                items = (last_tool.get("result") or {}).get("items") or []
                if items:
                    dish_id = items[0]["dish_id"]
                    return ProviderResponse(
                        text="",
                        tool_calls=[
                            ToolCallRequest(
                                id="tc-upd",
                                name="update_cart",
                                arguments={"dish_id": dish_id, "quantity": 2},
                            )
                        ],
                        usage=ProviderUsage(model="deterministic-test"),
                    )
            if last_tool.get("name") == "update_cart":
                return ProviderResponse(
                    text="",
                    tool_calls=[ToolCallRequest(id="tc-prev2", name="preview_order", arguments={})],
                    usage=ProviderUsage(model="deterministic-test"),
                )
            if last_tool.get("name") == "preview_order":
                return ProviderResponse(
                    text="I updated the quantity to 2 and generated a fresh order preview. Please review and confirm.",
                    usage=ProviderUsage(model="deterministic-test"),
                )

        # Turn 1: Initial natural-language ordering request -> search_dishes -> add_to_cart -> preview_order
        if not tool_msgs:
            return ProviderResponse(
                text="",
                tool_calls=[
                    ToolCallRequest(
                        id="tc-search",
                        name="search_dishes",
                        arguments={"limit": 3},
                    )
                ],
                usage=ProviderUsage(model="deterministic-test"),
            )

        last_tool = tool_msgs[-1]
        if last_tool.get("name") == "search_dishes":
            items = (last_tool.get("result") or {}).get("items") or []
            if not items:
                return ProviderResponse(
                    text="No matching safe dishes were found.",
                    usage=ProviderUsage(model="deterministic-test"),
                )
            dish = items[0]
            return ProviderResponse(
                text="",
                tool_calls=[
                    ToolCallRequest(
                        id="tc-add",
                        name="add_to_cart",
                        arguments={"dish_id": dish["id"], "quantity": 1},
                    )
                ],
                usage=ProviderUsage(model="deterministic-test"),
            )

        if last_tool.get("name") == "add_to_cart":
            return ProviderResponse(
                text="",
                tool_calls=[ToolCallRequest(id="tc-prev", name="preview_order", arguments={})],
                usage=ProviderUsage(model="deterministic-test"),
            )

        if last_tool.get("name") == "preview_order":
            res = last_tool.get("result") or {}
            conf_id = res.get("confirmation_id", "")
            total_rupees = res.get("total_rupees", 0)
            return ProviderResponse(
                text=f"I prepared your safe order preview (total ₹{total_rupees}, confirmation {conf_id}). Please review and confirm to place the order.",
                usage=ProviderUsage(model="deterministic-test"),
            )

        return ProviderResponse(
            text=f"Processed request ({json.dumps(last_tool.get('name'))}).",
            usage=ProviderUsage(model="deterministic-test"),
        )
