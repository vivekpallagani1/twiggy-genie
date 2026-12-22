"""Phase 5 deterministic & real-MCP integration tests for Genie AI agent."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections import deque
from typing import Any
from uuid import uuid4

import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agent import orchestrator
from app.agent.providers.base import ProviderResponse, ProviderUsage, ToolCallRequest, ToolDeclaration
from app.agent.providers.gemini import GeminiProvider, convert_tools_to_gemini_declarations
from app.agent.tool_policy import filter_authorized_tools, validate_and_harden_tool_call
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_session_factory
from app.main import create_app
from app.models.catalogue import Dish, Restaurant
from app.models.order import Order
from app.models.user import User
from app.scripts.seed import seed_catalogue
from tests.db_guard import require_test_postgres


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(autouse=True)
def _reset_rl() -> None:
    auth_rate_limiter.reset()


@pytest.fixture(scope="module")
def live_server() -> tuple[str, TestClient]:
    require_test_postgres()
    with get_session_factory()() as session:
        with session.begin():
            seed_catalogue(session, get_settings().data_dir)

    port = _find_free_port()
    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            r = httpx2.get(f"{base_url}/ready", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("Live test server failed to start.")

    yield base_url, TestClient(app)

    server.should_exit = True
    thread.join(timeout=5.0)


class FakeLLMProvider:
    """Deterministic scripted provider for reproducible agent orchestration tests."""

    def __init__(self, responses: list[ProviderResponse]) -> None:
        self._queue: deque[ProviderResponse] = deque(responses)
        self.seen_tool_names: list[str] = []

    async def generate(
        self,
        *,
        system_instruction: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDeclaration],
        timeout_seconds: int,
    ) -> ProviderResponse:
        self.seen_tool_names = [t.name for t in tools]
        if not self._queue:
            return ProviderResponse(
                text="Done.",
                tool_calls=[],
                usage=ProviderUsage(model="fake-flash", input_tokens=10, output_tokens=5, total_tokens=15),
                latency_ms=5,
            )
        return self._queue.popleft()


def _create_web_user(client: TestClient, *, diet: str = "veg", allergens: list[str] | None = None) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": f"genie-{uuid4().hex[:10]}@example.com",
            "password": "StrongPassword!123",
            "diet": diet,
            "allergens": allergens or ["peanut"],
            "city": "Bengaluru",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    addr = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Home", "address_line": "10 MG Road", "city": "Bengaluru", "is_default": True},
    )
    assert addr.status_code == 201
    return headers, reg.json()["user"]["id"]


def test_gemini_schema_conversion_and_missing_key_handling(
    live_server: tuple[str, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    base_url, client = live_server
    # Missing API key raises 503 PROVIDER_UNAVAILABLE cleanly
    with pytest.raises(AppError) as exc:
        GeminiProvider(settings=Settings(gemini_api_key=""))
    assert exc.value.code == "PROVIDER_UNAVAILABLE"

    # Schema conversion handles anyOf nullable unions and preserves enums/bounds
    decls = convert_tools_to_gemini_declarations(
        [
            ToolDeclaration(
                name="search_restaurants",
                description="Search",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "city": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                        "sort_by": {"type": "string", "enum": ["rating", "name"]},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                    },
                    "required": ["city"],
                },
            )
        ]
    )
    assert len(decls) == 1
    assert decls[0].name == "search_restaurants"

    # Test API returns 503 when GEMINI_API_KEY is unset
    headers, _ = _create_web_user(client)
    sess = client.post("/api/genie/sessions", headers=headers, json={"title": "Test"}).json()
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("AGENT_MCP_BASE_URL", base_url)
    get_settings.cache_clear()
    try:
        msg_resp = client.post(
            f"/api/genie/sessions/{sess['id']}/messages",
            headers=headers,
            json={"message": "Find me veg dosa"},
        )
        assert msg_resp.status_code == 503
        assert msg_resp.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
    finally:
        monkeypatch.delenv("LLM_PROVIDER", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("AGENT_MCP_BASE_URL", raising=False)
        get_settings.cache_clear()


def test_tool_policy_blocks_place_order_destructive_ops_and_relaxation() -> None:
    tools = [
        ToolDeclaration("search_restaurants", "Search", {}),
        ToolDeclaration("add_to_cart", "Add", {}),
        ToolDeclaration("place_order", "Place", {}),
        ToolDeclaration("cancel_order", "Cancel", {}),
        ToolDeclaration("clear_cart", "Clear", {}),
    ]
    auth_tools = filter_authorized_tools(tools, allowed_destructive_ops=())
    names = {t.name for t in auth_tools}
    assert "place_order" not in names
    assert "cancel_order" not in names
    assert "clear_cart" not in names
    assert "search_restaurants" in names

    with pytest.raises(AppError) as unauth:
        validate_and_harden_tool_call(
            "place_order", {}, authorized_tool_names=names, active_constraints={}
        )
    assert unauth.value.code == "UNAUTHORIZED_TOOL_CALL"

    with pytest.raises(AppError) as forbidden_arg:
        validate_and_harden_tool_call(
            "add_to_cart",
            {"dish_id": "D0001", "user_id": "someone-else"},
            authorized_tool_names=names,
            active_constraints={},
        )
    assert forbidden_arg.value.code == "FORBIDDEN_TOOL_ARGUMENT"

    # Relaxation attempt is overridden with active_constraints
    hardened = validate_and_harden_tool_call(
        "add_to_cart",
        {"dish_id": "D0001", "max_total_rupees": 900, "requested_diet": "nonveg"},
        authorized_tool_names=names,
        active_constraints={"max_total_rupees": 300, "requested_diet": "jain", "extra_allergens": ["dairy"]},
    )
    assert hardened["max_total_rupees"] == 300
    assert hardened["requested_diet"] == "jain"
    assert hardened["extra_allergens"] == ["dairy"]


def test_genie_clarification_safe_preview_trusted_approval_and_high_value(
    live_server: tuple[str, TestClient],
) -> None:
    base_url, client = live_server
    headers, user_id = _create_web_user(client, diet="veg", allergens=["peanut"])
    headers_b, _ = _create_web_user(client, diet="veg")

    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "Veg Order"}).json()["id"]

    # Cross-user session access rejected
    assert client.get(f"/api/genie/sessions/{sess_id}", headers=headers_b).status_code == 404

    # Ambiguous request asks 1 clarifying question without calling LLM
    ambig = client.post(
        f"/api/genie/sessions/{sess_id}/messages",
        headers=headers,
        json={"message": "something nice"},
    )
    assert ambig.status_code == 200
    assert ambig.json()["events"][1]["event"] == "clarification_required"

    # Ambiguous "make it two" with empty cart asks clarifying question
    ambig2 = client.post(
        f"/api/genie/sessions/{sess_id}/messages",
        headers=headers,
        json={"message": "make it two"},
    )
    assert ambig2.status_code == 200
    assert ambig2.json()["events"][1]["event"] == "clarification_required"

    # Find a safe veg dish >= 400 INR in Bengaluru
    with get_session_factory()() as db:
        dish = db.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.price_paise >= 40000,
                ~Dish.allergens.contains(["peanut"]),
            )
        ).first()
        assert dish is not None
        safe_dish_id = dish.id

    # Scripted FakeLLMProvider runs real /mcp tools: add_to_cart -> preview_order
    fake_provider = FakeLLMProvider(
        [
            ProviderResponse(
                text="",
                tool_calls=[
                    ToolCallRequest(
                        id="tc_1",
                        name="add_to_cart",
                        arguments={"dish_id": safe_dish_id, "quantity": 1},
                    )
                ],
                usage=ProviderUsage(model="fake-flash", input_tokens=20, output_tokens=10, total_tokens=30),
                latency_ms=10,
            ),
            ProviderResponse(
                text="",
                tool_calls=[ToolCallRequest(id="tc_2", name="preview_order", arguments={})],
                usage=ProviderUsage(model="fake-flash", input_tokens=30, output_tokens=10, total_tokens=40),
                latency_ms=10,
            ),
            ProviderResponse(
                text="I've prepared your order preview. Please approve to place it.",
                tool_calls=[],
                usage=ProviderUsage(model="fake-flash", input_tokens=40, output_tokens=15, total_tokens=55),
                latency_ms=10,
            ),
        ]
    )

    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        turn = asyncio.run(
            orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Order a paneer dish under 900",
                provider_factory=lambda _cfg: fake_provider,
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert "place_order" not in fake_provider.seen_tool_names
        assert turn.context.get("pending_confirmation_id") is not None
        assert turn.context.get("active_constraints", {}).get("max_total_rupees") == 900
        # Zero orders placed before explicit user approval
        assert db.query(Order).filter(Order.user_id == user.id).count() == 0

    # Trusted approval places the order
    app_resp = client.post(f"/api/genie/sessions/{sess_id}/approve", headers=headers)
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "ORDER_PLACED"
    assert app_resp.json()["order"]["status"] == "PLACED"

    # High-value (> INR 2,000) requires two separate approvals
    fake_hv = FakeLLMProvider(
        [
            ProviderResponse(
                text="",
                tool_calls=[
                    ToolCallRequest(
                        id="tc_hv1",
                        name="add_to_cart",
                        arguments={"dish_id": safe_dish_id, "quantity": 6},
                    )
                ],
            ),
            ProviderResponse(
                text="",
                tool_calls=[ToolCallRequest(id="tc_hv2", name="preview_order", arguments={})],
            ),
            ProviderResponse(text="High-value preview ready. Please approve twice."),
        ]
    )
    # Reset session constraints so 6x400 > 900 isn't blocked by previous 900 budget
    client.delete(f"/api/genie/sessions/{sess_id}/constraints", headers=headers)

    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        turn_hv = asyncio.run(
            orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Order 6 of that dish",
                provider_factory=lambda _cfg: fake_hv,
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert turn_hv.context["pending_high_value_confirm"] is True

    # First approval returns AWAITING_HIGH_VALUE_APPROVAL (no order yet)
    hv1 = client.post(f"/api/genie/sessions/{sess_id}/approve", headers=headers)
    assert hv1.status_code == 200
    assert hv1.json()["status"] == "AWAITING_HIGH_VALUE_APPROVAL"
    assert hv1.json()["order"] is None

    # Second approval places the high-value order
    hv2 = client.post(f"/api/genie/sessions/{sess_id}/approve-high-value", headers=headers)
    assert hv2.status_code == 200
    assert hv2.json()["status"] == "ORDER_PLACED"
    assert hv2.json()["order"]["total_paise"] > 200_000


def test_genie_streaming_sse_and_constraint_persistence_after_clear_cart(
    live_server: tuple[str, TestClient],
) -> None:
    base_url, client = live_server
    headers, user_id = _create_web_user(client, diet="veg")
    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "SSE"}).json()["id"]

    # Stream an ambiguous clarification over SSE (tests real StreamingResponse without needing Gemini)
    sse_resp = client.post(
        f"/api/genie/sessions/{sess_id}/stream",
        headers=headers,
        json={"message": "something nice"},
    )
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    body = sse_resp.text
    assert "event: message_start" in body
    assert "event: clarification_required" in body
    assert "event: message_complete" in body
    assert "Bearer" not in body

    # Verify constraints persist in chat_sessions.context_json even after clear_cart
    fake_clear = FakeLLMProvider(
        [
            ProviderResponse(
                text="",
                tool_calls=[ToolCallRequest(id="tc_clr", name="clear_cart", arguments={})],
            ),
            ProviderResponse(text="Cart cleared, keeping your ₹300 budget."),
        ]
    )
    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        turn = asyncio.run(
            orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Clear my cart and keep it under 300",
                provider_factory=lambda _cfg: fake_clear,
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert turn.context["active_constraints"]["max_total_rupees"] == 300
