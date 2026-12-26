"""Phase 8 PostgreSQL integration tests for G2 Preference Memory and G3 Live Order SSE."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.order import Order, OrderEvent
from app.services import catalogue_service, preference_service
from app.services.simulator_service import advance_order_lifecycle
from tests.db_guard import require_test_postgres


@pytest.fixture()
def client() -> TestClient:
    require_test_postgres()
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as tc:
        yield tc


def _register_and_add_address(
    client: TestClient, *, diet: str = "veg", allergens: list[str] | None = None
) -> tuple[str, dict[str, str]]:
    email = f"phase8-{uuid.uuid4().hex[:10]}@example.com"
    pw = "StrongPassword123!"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "full_name": "Phase8 User",
            "diet": diet,
            "allergens": allergens or [],
            "city": "Bengaluru",
            "default_budget_rupees": 600,
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    addr = client.post(
        "/api/addresses",
        headers=headers,
        json={
            "label": "Home",
            "address_line": "100ft Rd Indiranagar",
            "city": "Bengaluru",
            "lat": 12.9716,
            "lng": 77.5946,
            "is_default": True,
        },
    )
    assert addr.status_code == 201, addr.text
    return reg.json()["user"]["id"], headers


def _place_veg_order(client: TestClient, headers: dict[str, str]) -> dict:
    # Find an open Bengaluru restaurant with a veg dish
    rests = client.get(
        "/api/restaurants",
        headers=headers,
        params={"city": "Bengaluru", "open_only": True, "diet": "veg", "limit": 5},
    )
    assert rests.status_code == 200
    rest_id = rests.json()["items"][0]["id"]
    menu = client.get(
        f"/api/restaurants/{rest_id}/menu",
        headers=headers,
        params={"diet": "veg", "limit": 10},
    )
    assert menu.status_code == 200
    dish = menu.json()["items"][0]

    add = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish["id"], "quantity": 1},
    )
    assert add.status_code in (200, 201), add.text

    prev = client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200, prev.text
    conf_id = prev.json()["confirmation_id"]

    app1 = client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers)
    assert app1.status_code == 200, app1.text

    placed = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={"confirmation_id": conf_id},
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


def test_g2_preference_memory_lifecycle_reset_and_safety_precedence(client: TestClient) -> None:
    user_id, headers = _register_and_add_address(client, diet="veg", allergens=[])

    # 1. New user has empty preferences
    p0 = client.get("/api/profile/preferences", headers=headers)
    assert p0.status_code == 200
    assert p0.json()["order_count"] == 0
    assert p0.json()["favorite_cuisines"] == []

    # 2. Place two orders: cancel one, deliver the other
    cancelled_order = _place_veg_order(client, headers)
    cancel_res = client.post(
        f"/api/orders/{cancelled_order['id']}/cancel",
        headers=headers,
        json={"reason": "Changed mind"},
    )
    assert cancel_res.status_code == 200

    # Cancelled order must NOT be learned
    p1 = client.get("/api/profile/preferences", headers=headers)
    assert p1.json()["order_count"] == 0

    delivered_order = _place_veg_order(client, headers)
    # Non-delivered (PLACED) order must NOT be learned yet
    p2 = client.get("/api/profile/preferences", headers=headers)
    assert p2.json()["order_count"] == 0

    # Advance order to DELIVERED using simulator_service
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        advance_order_lifecycle(
            db,
            delivered_order["id"],
            now=datetime.now(UTC) + timedelta(minutes=10),
        )
        db.commit()

    p3 = client.get("/api/profile/preferences", headers=headers)
    assert p3.status_code == 200
    body3 = p3.json()
    assert body3["order_count"] == 1
    assert len(body3["favorite_cuisines"]) == 1
    assert len(body3["favorite_dishes"]) == 1
    assert body3["typical_order_total_paise"] == delivered_order["total_paise"]

    # Idempotent recomputation
    p3_again = client.get("/api/profile/preferences", headers=headers)
    assert p3_again.json()["order_count"] == 1

    # 3. Disable personalization
    disabled = client.patch(
        "/api/profile/preferences/settings",
        headers=headers,
        json={"personalization_enabled": False},
    )
    assert disabled.status_code == 200
    assert disabled.json()["personalization_enabled"] is False
    assert disabled.json()["favorite_cuisines"] == []

    # Re-enable
    enabled = client.patch(
        "/api/profile/preferences/settings",
        headers=headers,
        json={"personalization_enabled": True},
    )
    assert enabled.json()["order_count"] == 1

    # 4. Reset preferences preserves order history but clears learned prefs
    reset_res = client.delete("/api/profile/preferences", headers=headers)
    assert reset_res.status_code == 200
    assert reset_res.json()["order_count"] == 0
    assert reset_res.json()["reset_at"] is not None

    # Subsequent GET must NOT reconstruct pre-reset order
    p_after_reset = client.get("/api/profile/preferences", headers=headers)
    assert p_after_reset.json()["order_count"] == 0
    assert client.get(f"/api/orders/{delivered_order['id']}", headers=headers).status_code == 200

    # 5. External MCP token cannot access /api/profile/preferences
    eval_tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    assert (
        client.get("/api/profile/preferences", headers={"Authorization": f"Bearer {eval_tok}"}).status_code
        == 403
    )

    # 6. Safety precedence: even if user previously liked a dish, adding an allergen or strict diet filters it out
    with SessionLocal() as db:
        res = catalogue_service.search_dishes(
            db,
            city="Bengaluru",
            diet="jain",
            exclude_allergens=["peanut", "dairy"],
            preferred_cuisines=[body3["favorite_cuisines"][0]["cuisine"]],
            preferred_dish_ids=[body3["favorite_dishes"][0]["dish_id"]],
            limit=20,
        )
        for item in res.items:
            assert item.veg_type == "veg" and item.jain_friendly is True
            assert "peanut" not in item.allergens and "dairy" not in item.allergens


def test_g3_authenticated_order_sse_stream_replay_and_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORDER_STAGE_INTERVAL_SECONDS", "1")
    monkeypatch.setenv("ORDER_SSE_POLL_SECONDS", "0.2")
    get_settings.cache_clear()

    _, headers_a = _register_and_add_address(client)
    _, headers_b = _register_and_add_address(client)

    order = _place_veg_order(client, headers_a)
    order_id = order["id"]

    # Missing auth -> 401
    assert client.get(f"/api/orders/{order_id}/events").status_code == 401
    # Foreign user -> 404
    assert client.get(f"/api/orders/{order_id}/events", headers=headers_b).status_code == 404

    # Cancelled order emits snapshot + order_cancelled + stream_complete immediately
    cancelled = _place_veg_order(client, headers_a)
    client.post(f"/api/orders/{cancelled['id']}/cancel", headers=headers_a, json={"reason": "test"})
    with client.stream("GET", f"/api/orders/{cancelled['id']}/events", headers=headers_a) as resp:
        assert resp.status_code == 200
        text = "".join(resp.iter_text())
        assert "event: order_snapshot" in text
        assert "event: order_cancelled" in text
        assert "event: stream_complete" in text

    # Live lifecycle progression to DELIVERED over SSE
    with client.stream("GET", f"/api/orders/{order_id}/events", headers=headers_a) as resp:
        assert resp.status_code == 200
        text = "".join(resp.iter_text())
        assert "event: order_snapshot" in text
        assert "event: order_status_changed" in text
        assert "event: order_delivered" in text
        assert "event: stream_complete" in text

    # Replay with Last-Event-ID on completed order does not duplicate earlier events
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        first_ev = db.scalar(
            select(OrderEvent)
            .where(OrderEvent.order_id == order_id)
            .order_by(OrderEvent.created_at.asc())
        )
        assert first_ev is not None
        cursor_id = str(first_ev.id)

    with client.stream(
        "GET",
        f"/api/orders/{order_id}/events",
        headers={**headers_a, "Last-Event-ID": cursor_id},
    ) as resp:
        assert resp.status_code == 200
        replay_text = "".join(resp.iter_text())
        assert f"id: {cursor_id}\n" not in replay_text
        assert "event: order_delivered" in replay_text
