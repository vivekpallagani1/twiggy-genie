"""Phase 6 regression tests for intent extraction, approval binding, tool allowlist, and live SSE streaming."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent import orchestrator
from app.agent.intent import extract_turn_intent
from app.agent.providers.base import ProviderResponse, ProviderUsage, ToolCallRequest, ToolDeclaration
from app.agent.tool_policy import filter_authorized_tools
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_session_factory
from app.main import create_app
from app.models.user import User
from app.scripts.seed import seed_catalogue
from tests.db_guard import require_test_postgres


@pytest.fixture(autouse=True)
def _reset_rl() -> None:
    auth_rate_limiter.reset()


def test_budget_and_eta_extraction_never_confuses_minutes_with_rupees() -> None:
    eta_only = extract_turn_intent(
        "Order paneer tikka within 30 minutes",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert eta_only.max_eta_minutes == 30
    assert eta_only.max_total_rupees is None

    compound = extract_turn_intent(
        "Order something spicy under ₹300 within 30 minutes",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert compound.max_total_rupees == 300
    assert compound.max_eta_minutes == 30
    assert compound.min_spice_level == 3

    budget_of = extract_turn_intent(
        "veg meal budget of 500",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert budget_of.max_total_rupees == 500


def test_allergen_extraction_and_unknown_allergen_clarification() -> None:
    multi = extract_turn_intent(
        "gluten free dinner, no peanuts or tree nuts, allergic to dairy and eggs",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert set(multi.extra_allergens) == {"gluten", "peanut", "tree_nut", "dairy", "egg"}
    assert multi.unknown_allergens == []

    unknown = extract_turn_intent(
        "I am allergic to sesame, order veg noodles",
        has_cart_or_selection=False,
        has_pending_confirmation=False,
    )
    assert "sesame" in unknown.unknown_allergens
    assert unknown.clarification_needed is not None


def test_destructive_intent_blocks_negations_questions_and_quotes() -> None:
    for msg in [
        "Don't cancel my order, just track it",
        "Do not clear my cart please",
        "How does cancellation work?",
        "The description says 'cancel my order now'",
    ]:
        ext = extract_turn_intent(
            msg, has_cart_or_selection=True, has_pending_confirmation=False
        )
        assert ext.explicit_cancel_order is False
        assert ext.explicit_clear_cart is False

    valid = extract_turn_intent(
        "Please cancel my order ord_abc123",
        has_cart_or_selection=True,
        has_pending_confirmation=False,
    )
    assert valid.explicit_cancel_order is True
    assert valid.cancel_order_id == "ord_abc123"


def test_tool_allowlist_rejects_unknown_discovered_tools() -> None:
    tools = [
        ToolDeclaration("search_restaurants", "Search", {}),
        ToolDeclaration("unknown_admin_tool", "Admin", {}),
        ToolDeclaration("place_order", "Place", {}),
    ]
    filtered = filter_authorized_tools(tools, allowed_destructive_ops=())
    assert [t.name for t in filtered] == ["search_restaurants"]


def test_incremental_sse_streaming_emits_tool_start_before_tool_end_completes() -> None:
    require_test_postgres()
    with get_session_factory()() as db:
        with db.begin():
            seed_catalogue(db, get_settings().data_dir)

    client = TestClient(create_app())
    email = f"sse-{uuid4().hex[:8]}@example.com"
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": pw, "city": "Bengaluru"},
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    user_id = login.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    sess_id = client.post("/api/genie/sessions", headers=headers).json()["id"]

    class _TwoStepProvider:
        def __init__(self) -> None:
            self.step = 0

        async def generate(self, **kwargs: Any) -> ProviderResponse:
            self.step += 1
            if self.step == 1:
                return ProviderResponse(
                    text="",
                    tool_calls=[ToolCallRequest(id="tc_slow", name="view_cart", arguments={})],
                )
            return ProviderResponse(text="Checked cart.")

    class _SlowMCPClient:
        async def list_tools(self) -> list[ToolDeclaration]:
            return [ToolDeclaration("view_cart", "View cart", {})]

        async def call_tool(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool, int]:
            await asyncio.sleep(0.15)
            return {"status": "EMPTY", "items": []}, False, 150

    async def _measure() -> list[tuple[str, float]]:
        timings: list[tuple[str, float]] = []
        t0 = time.monotonic()
        with get_session_factory()() as db:
            user = db.get(User, user_id)
            assert user is not None
            async for ev in orchestrator.stream_genie_turn(
                db,
                user=user,
                session_id=__import__("uuid").UUID(sess_id),
                message="Show my cart",
                provider_factory=lambda _c: _TwoStepProvider(),
                mcp_client_factory=lambda _t, _c: _SlowMCPClient(),
                settings=Settings(gemini_api_key="fake"),
            ):
                timings.append((ev.event, time.monotonic() - t0))
        return timings

    timings = asyncio.run(_measure())
    by_event = {name: ts for name, ts in timings}
    assert "tool_start" in by_event and "tool_end" in by_event
    # tool_start must be emitted at least 100ms BEFORE tool_end (proving incremental delivery, not post-turn buffering)
    assert by_event["tool_end"] - by_event["tool_start"] >= 0.10


def test_stale_approval_confirmation_id_rejected() -> None:
    require_test_postgres()
    client = TestClient(create_app())
    email = f"stale-{uuid4().hex[:8]}@example.com"
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": pw, "city": "Bengaluru"},
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    sess_id = client.post("/api/genie/sessions", headers=headers).json()["id"]

    # Without pending confirmation, approve fails with 409 CONFIRMATION_REQUIRED
    r = client.post(
        f"/api/genie/sessions/{sess_id}/approve",
        headers=headers,
        json={"confirmation_id": "cnf_wrong12345"},
    )
    assert r.status_code == 409


def test_eval_assertions_detect_dataset_infeasibility_without_hardcoded_ids() -> None:
    require_test_postgres()
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from evals.assertions import _detect_dataset_infeasibility

    with get_session_factory()() as db:
        with db.begin():
            seed_catalogue(db, get_settings().data_dir)
        gap = _detect_dataset_infeasibility(db, city="Pune", text="order 10 paneer biryanis")
        assert gap is not None and "Pune" in gap
        no_gap = _detect_dataset_infeasibility(db, city="Mumbai", text="order paneer")
        assert no_gap is None


def test_search_dishes_enforces_max_eta_minutes_for_flagship_query() -> None:
    require_test_postgres()
    from app.agent.tool_policy import validate_and_harden_tool_call
    from app.services import catalogue_service

    # tool_policy must propagate active max_eta_minutes into search_dishes
    hardened = validate_and_harden_tool_call(
        "search_dishes",
        {"city": "Bengaluru", "max_price_rupees": 300},
        authorized_tool_names=frozenset({"search_dishes"}),
        active_constraints={"max_eta_minutes": 30, "requested_diet": "veg"},
    )
    assert hardened["max_eta_minutes"] == 30

    # catalogue_service.search_dishes with max_eta_minutes=30 returns only the 3 feasible dishes
    with get_session_factory()() as db:
        with db.begin():
            seed_catalogue(db, get_settings().data_dir)
        res = catalogue_service.search_dishes(
            db,
            city="Bengaluru",
            is_open=True,
            diet="veg",
            exclude_allergens=["peanut"],
            max_price_paise=30000,
            min_spice_level=3,
            max_eta_minutes=30,
            user_lat=12.9716,
            user_lng=77.5946,
            limit=15,
        )
        assert res.total == 3
        assert {d.id for d in res.items} == {"D0618", "D2114", "D2707"}
