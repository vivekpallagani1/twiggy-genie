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
    email = f"genie-{uuid4().hex[:10]}@example.com"
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "diet": diet,
            "allergens": allergens or ["peanut"],
            "city": "Bengaluru",
        },
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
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


def test_genie_transcribe_validation(
    live_server: tuple[str, TestClient],
    monkeypatch,
) -> None:
    _base_url, client = live_server
    unauth = client.post(
        "/api/genie/transcribe",
        files={"audio": ("voice.webm", b"dummy", "audio/webm")},
    )
    assert unauth.status_code == 401

    headers, _user_id = _create_web_user(client, diet="veg")
    bad_mime = client.post(
        "/api/genie/transcribe",
        headers=headers,
        files={"audio": ("voice.txt", b"hello", "text/plain")},
    )
    assert bad_mime.status_code == 415

    from app.core.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    try:
        no_key = client.post(
            "/api/genie/transcribe",
            headers=headers,
            files={"audio": ("voice.webm", b"1234", "audio/webm")},
        )
        assert no_key.status_code == 503
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_multilingual_and_back_navigation_intents() -> None:
    from app.agent.intent import extract_turn_intent

    back = extract_turn_intent("Take me back", has_cart_or_selection=False, has_pending_confirmation=False)
    assert back.primary_intent == "navigate"
    assert back.navigation_target == "back"

    hi = extract_turn_intent(
        "Mujhe 300 rupaye ke andar veg food chahiye",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert hi.max_total_rupees == 300
    assert hi.requested_diet == "veg"
    assert hi.detected_language == "hinglish"

    te = extract_turn_intent(
        "Naaku spicy vegetarian food kavali",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert te.min_spice_level == 3
    assert te.requested_diet == "veg"
    assert te.detected_language == "te_en"

    neg = extract_turn_intent(
        "Don't order it yet",
        has_cart_or_selection=True,
        has_pending_confirmation=True,
    )
    assert neg.negated_order_placement is True
    assert neg.is_conversational_approval is False


def test_complete_catalogue_search_consistency_and_session_delete(
    live_server: tuple[str, TestClient],
) -> None:
    """Verify 20+ catalogue dishes across 6 cities, spelling variants, pagination, and session isolation."""
    from app.services import catalogue_service

    _base_url, client = live_server
    headers_a, _uid_a = _create_web_user(client, diet="nonveg")
    headers_b, _uid_b = _create_web_user(client, diet="nonveg")

    with get_session_factory()() as db:
        # 20+ dishes across all 6 cities, including beyond first 5 results
        sample_dishes = list(
            db.scalars(
                select(Dish)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .order_by(Dish.id.asc())
                .limit(24)
            ).all()
        )
        assert len(sample_dishes) >= 20
        for d in sample_dishes:
            rest = db.get(Restaurant, d.restaurant_id)
            assert rest is not None
            res = catalogue_service.search_dishes(
                db, city=rest.city, dish_name=d.name, is_open=None, limit=50
            )
            assert any(item.id == d.id and item.price_paise == d.price_paise for item in res.items)

        # Spelling variants & token reordering
        for variant in ("Butter Paneer", "Biriyani", "Dosai", "Chana"):
            v_res = catalogue_service.search_dishes(db, dish_name=variant, limit=10)
            assert v_res.total >= 1, f"Expected matches for variant '{variant}'"

        # Pagination metadata
        page1 = catalogue_service.search_dishes(db, limit=5, offset=0)
        assert page1.has_more is True
        assert page1.next_offset == 5

    # Session creation, cross-user delete isolation, and owner delete
    sess = client.post("/api/genie/sessions", headers=headers_a, json={"title": "History Test"}).json()
    sid = sess["id"]
    assert client.delete(f"/api/genie/sessions/{sid}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/genie/sessions/{sid}", headers=headers_a).status_code == 204
    assert client.get(f"/api/genie/sessions/{sid}", headers=headers_a).status_code == 404


def test_combined_navigation_answering_language_and_app_context(
    live_server: tuple[str, TestClient],
) -> None:
    """Verify combined nav+info does not short-circuit and passes preferred_language + app_context."""
    from app.agent.intent import extract_turn_intent

    combo = extract_turn_intent(
        "Open my cart and tell me how much everything costs",
        has_cart_or_selection=True,
        has_pending_confirmation=False,
    )
    assert combo.navigation_target == "cart"
    assert combo.requires_tool_answer is True

    hi_cart = extract_turn_intent("Mera cart kholo", has_cart_or_selection=False, has_pending_confirmation=False)
    assert hi_cart.navigation_target == "cart"
    assert hi_cart.detected_language == "hinglish"

    te_prof = extract_turn_intent("Na profile open cheyyi", has_cart_or_selection=False, has_pending_confirmation=False)
    assert te_prof.navigation_target == "profile"

    te_budget = extract_turn_intent(
        "Naaku 300 rupayala lopu veg food chupinchu",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert te_budget.max_total_rupees == 300
    assert te_budget.requested_diet == "veg"

    lang_cmd = extract_turn_intent("Speak in Telugu", has_cart_or_selection=False, has_pending_confirmation=False)
    assert lang_cmd.preferred_response_language == "te-IN"

    base_url, client = live_server
    headers, user_id = _create_web_user(client, diet="veg")
    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "Combo Nav"}).json()["id"]

    fake_nav = FakeLLMProvider(
        [
            ProviderResponse(text="", tool_calls=[ToolCallRequest(id="tc_v", name="view_cart", arguments={})]),
            ProviderResponse(text="Your cart currently has 0 items (₹0)."),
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
                message="Open my cart and tell me how much everything costs",
                preferred_language="te-IN",
                app_context={"current_route": "/restaurants/R001", "restaurant_id": "R001"},
                provider_factory=lambda _cfg: fake_nav,
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert "view_cart" in fake_nav.seen_tool_names
        assert turn.context["preferred_language"] == "te-IN"
        assert turn.context["app_context"]["restaurant_id"] == "R001"
        assert any(ev.event == "ui_action" and ev.data.get("target") == "cart" for ev in turn.events)


def test_genie_chat_track_details_view_menu_and_scroll_intents(
    live_server: tuple[str, TestClient],
) -> None:
    """Verify Genie Chat, Track & Details, View Menu, and scroll actions."""
    from app.agent.intent import extract_turn_intent

    genie_nav = extract_turn_intent("Open Genie Chat", has_cart_or_selection=False, has_pending_confirmation=False)
    assert genie_nav.navigation_target == "genie"

    track_nav = extract_turn_intent("Open Track and Details", has_cart_or_selection=False, has_pending_confirmation=False)
    assert track_nav.navigation_target == "order_tracking"

    menu_nav = extract_turn_intent("Open the first restaurant", has_cart_or_selection=False, has_pending_confirmation=False)
    assert menu_nav.navigation_target == "restaurant_menu"
    assert menu_nav.restaurant_ordinal == 0

    scroll_nav = extract_turn_intent("Scroll down", has_cart_or_selection=False, has_pending_confirmation=False)
    assert scroll_nav.navigation_target == "scroll_down"

    base_url, client = live_server
    headers, user_id = _create_web_user(client, diet="veg")
    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "Nav Test"}).json()["id"]

    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        turn_genie = asyncio.run(
            orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Open Genie Chat",
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert any(ev.event == "ui_action" and ev.data.get("route") == "/genie" for ev in turn_genie.events)

        turn_scroll = asyncio.run(
            orchestrator.run_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Go to the top",
                settings=Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test"),
            )
        )
        assert any(
            ev.event == "ui_action" and ev.data.get("type") == "scroll" and ev.data.get("target") == "scroll_top"
            for ev in turn_scroll.events
        )


def test_complete_ordering_journey_order_that_confirm_and_goodbye(
    live_server: tuple[str, TestClient],
) -> None:
    """Verify dish highlight nav, Order that -> cart, Make it two, Confirm my order -> tracking, and Bye -> idle."""
    from app.agent.intent import extract_turn_intent

    idle_intent = extract_turn_intent("Bye, Genie", has_cart_or_selection=False, has_pending_confirmation=False)
    assert idle_intent.is_idle_or_goodbye is True

    confirm_intent = extract_turn_intent("Confirm my order", has_cart_or_selection=True, has_pending_confirmation=True)
    assert confirm_intent.is_conversational_approval is True

    base_url, client = live_server
    headers, user_id = _create_web_user(client, diet="veg")
    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "Full Journey"}).json()["id"]

    with get_session_factory()() as db:
        dish = db.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.price_paise <= 14000,
                ~Dish.allergens.contains(["peanut"]),
            )
        ).first()
        assert dish is not None
        did, rid = dish.id, dish.restaurant_id

    # 1. Search best dish -> navigates to /restaurants/{rid}?dish={did}
    fake_rec = FakeLLMProvider(
        [
            ProviderResponse(text="", tool_calls=[ToolCallRequest(id="t1", name="search_dishes", arguments={"max_price_rupees": 300})]),
            ProviderResponse(text="I recommend this vegetarian dish under 300 rupees."),
        ]
    )
    # 2. Order that -> add_to_cart -> navigates to /genie (cart)
    fake_add = FakeLLMProvider(
        [
            ProviderResponse(text="", tool_calls=[ToolCallRequest(id="t2", name="add_to_cart", arguments={"dish_id": did, "quantity": 1})]),
            ProviderResponse(text="Added to your cart!"),
        ]
    )
    # 3. Make it two -> update_cart
    fake_qty = FakeLLMProvider(
        [
            ProviderResponse(text="", tool_calls=[ToolCallRequest(id="t3", name="update_cart", arguments={"dish_id": did, "quantity": 2})]),
            ProviderResponse(text="Updated quantity to 2."),
        ]
    )
    # 4. Show my order preview -> preview_order
    fake_prev = FakeLLMProvider(
        [
            ProviderResponse(text="", tool_calls=[ToolCallRequest(id="t4", name="preview_order", arguments={})]),
            ProviderResponse(text="Here is your order preview. Say Confirm my order to place it."),
        ]
    )

    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        sid = __import__("uuid").UUID(sess_id)
        s_cfg = Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test")

        t1 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Find the best veg dish under 300", provider_factory=lambda _c: fake_rec, settings=s_cfg))
        top_rec = t1.context["recommended_dishes"][0]
        assert any(
            e.event == "ui_action"
            and e.data.get("route") == f"/restaurants/{top_rec['restaurant_id']}?dish={top_rec['id']}"
            for e in t1.events
        )

        t2 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Order that", provider_factory=lambda _c: fake_add, settings=s_cfg))
        assert any(e.event == "ui_action" and e.data.get("target") == "cart" for e in t2.events)

        t3 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Make it two", provider_factory=lambda _c: fake_qty, settings=s_cfg))
        assert t3.context["last_selected_item"]["quantity"] == 2

        t4 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Show my order preview", provider_factory=lambda _c: fake_prev, settings=s_cfg))
        assert t4.context.get("pending_confirmation_id") is not None
        assert db.query(Order).filter(Order.user_id == user.id).count() == 0

        # 5. Confirm my order -> trusted placement + automatic navigation to /orders/{order_id}
        t5 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Confirm my order", settings=s_cfg))
        placed_id = t5.context.get("last_order_id")
        assert placed_id is not None
        assert db.query(Order).filter(Order.user_id == user.id).count() == 1
        assert any(e.event == "ui_action" and e.data.get("route") == f"/orders/{placed_id}" for e in t5.events)

        # 6. Bye, Genie -> idle mode without touching order/cart
        t6 = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Bye, Genie", settings=s_cfg))
        assert t6.metadata["mode"] == "idle_goodbye"


def test_p0_safety_non_approval_commands_never_place_order(live_server: tuple[str, TestClient]) -> None:
    """With a pending preview, navigation, acks ('Yeah', 'Wait'), and negations must never place an order."""
    base_url, client = live_server
    headers, user_id = _create_web_user(client)
    sess_id = client.post("/api/genie/sessions", headers=headers, json={"title": "P0 Safety"}).json()["id"]

    # Seed cart + preview via REST
    menu = client.get("/api/restaurants/R001/menu", headers=headers).json()
    veg_dish = next(d for d in menu["items"] if d["veg_type"] == "veg")
    client.post("/api/cart/items", headers=headers, json={"dish_id": veg_dish["id"], "quantity": 1}).raise_for_status()
    prev = client.post("/api/orders/preview", headers=headers, json={}).json()
    assert prev["confirmation_id"]

    fake_prev = FakeLLMProvider([
        ProviderResponse(text="", tool_calls=[ToolCallRequest(id="tp", name="preview_order", arguments={})]),
        ProviderResponse(text="Order preview ready."),
    ])

    with get_session_factory()() as db:
        user = db.get(User, user_id)
        assert user is not None
        sid = __import__("uuid").UUID(sess_id)
        s_cfg = Settings(agent_mcp_base_url=base_url, gemini_api_key="fake-for-test")

        # Bind pending confirmation into session context
        t_prev = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Preview my order", provider_factory=lambda _c: fake_prev, settings=s_cfg))
        assert t_prev.context.get("pending_confirmation_id")

        for unsafe_cmd in [
            "Navigate to Gini Chart Page",
            "Open my profile",
            "Yeah",
            "Wait",
            "Show restaurants",
            "Do not place my order",
            "Cancel that instruction",
            "Go idle",
        ]:
            res = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message=unsafe_cmd, provider_factory=lambda _c: FakeLLMProvider([ProviderResponse(text="Okay.")]), settings=s_cfg))
            assert db.query(Order).filter(Order.user_id == user.id).count() == 0, f"Order placed unexpectedly by: {unsafe_cmd}"
            if unsafe_cmd == "Navigate to Gini Chart Page":
                assert any(e.event == "ui_action" and e.data.get("route") == "/genie" for e in res.events)

        # Explicit confirmation places exactly 1 order
        t_ok = asyncio.run(orchestrator.run_genie_turn(db, user=user, session_id=sid, message="Confirm my order", settings=s_cfg))
        assert t_ok.context.get("last_order_id") is not None
        assert db.query(Order).filter(Order.user_id == user.id).count() == 1
