"""Phase 3 PostgreSQL integration tests for preview, approvals, placement, lifecycle, and CSRF."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_session_factory
from app.main import create_app
from app.models.catalogue import Dish, Restaurant
from app.models.order import Confirmation, Order, OrderEvent
from app.scripts.seed import seed_catalogue
from app.services import order_service
from app.services.simulator_service import LIFECYCLE_SEQUENCE, advance_order_lifecycle
from tests.db_guard import require_test_postgres


@pytest.fixture(autouse=True)
def _reset_rl() -> None:
    auth_rate_limiter.reset()


@pytest.fixture(scope="module")
def seeded_client() -> TestClient:
    require_test_postgres()
    with get_session_factory()() as session:
        with session.begin():
            seed_catalogue(session, get_settings().data_dir)
    return TestClient(create_app())


def _setup_user_with_cart(
    client: TestClient, *, min_price_paise: int = 10000, max_price_paise: int = 50000, qty: int = 1
) -> tuple[dict[str, str], str, str, str]:
    email = f"ord-{uuid4().hex[:10]}@example.com"
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "diet": "veg",
            "allergens": ["peanut"],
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
    addr_id = addr.json()["id"]

    with get_session_factory()() as session:
        stmt = (
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.price_paise >= min_price_paise,
                Dish.price_paise <= max_price_paise,
                ~Dish.allergens.contains(["peanut"]),
            )
            .order_by(Dish.price_paise.desc())
        )
        dish = session.scalars(stmt).first()
        assert dish is not None
        dish_id = dish.id

    add = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish_id, "quantity": qty, "address_id": addr_id},
    )
    assert add.status_code == 201
    return headers, addr_id, dish_id, reg.json()["user"]["id"]


def test_confirmation_bindings_invalidations_and_trusted_approval_flow(
    seeded_client: TestClient,
) -> None:
    headers, addr_id, dish_id, user_id = _setup_user_with_cart(seeded_client)
    headers_b, _, _, _ = _setup_user_with_cart(seeded_client)

    # Preview does not place an order
    prev = seeded_client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]
    assert seeded_client.get("/api/orders", headers=headers).json() == []

    # Random / missing / foreign confirmation rejected
    assert (
        seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": "cnf_fake1234"}).status_code
        == 404
    )
    assert (
        seeded_client.post("/api/orders", headers=headers_b, json={"confirmation_id": conf_id}).status_code
        == 404
    )

    # Unapproved confirmation rejected for web placement
    unapproved = seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert unapproved.status_code == 409
    assert unapproved.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    # External MCP token cannot access trusted web approval endpoint
    eval_tok = seeded_client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    ).json()["token"]
    assert (
        seeded_client.post(
            f"/api/orders/confirmations/{conf_id}/approve",
            headers={"Authorization": f"Bearer {eval_tok}"},
        ).status_code
        == 403
    )

    # Profile city change invalidates pending confirmation
    seeded_client.patch("/api/profile", headers=headers, json={"city": "Mumbai"})
    assert (
        seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers).status_code
        == 409
    )

    # Re-preview, approve, and place order with idempotency key
    prev2 = seeded_client.post("/api/orders/preview", headers=headers)
    conf2 = prev2.json()["confirmation_id"]
    app1 = seeded_client.post(f"/api/orders/confirmations/{conf2}/approve", headers=headers)
    assert app1.status_code == 200
    assert app1.json()["ready_to_place"] is True

    idem_headers = {**headers, "Idempotency-Key": f"idem-{uuid4().hex}"}
    placed1 = seeded_client.post("/api/orders", headers=idem_headers, json={"confirmation_id": conf2})
    assert placed1.status_code == 201
    order_id = placed1.json()["id"]

    # Idempotent retry returns exact same order
    placed_retry = seeded_client.post("/api/orders", headers=idem_headers, json={"confirmation_id": conf2})
    assert placed_retry.status_code == 201
    assert placed_retry.json()["id"] == order_id

    # Reusing same confirmation without idempotency key fails (CONFIRMATION_ALREADY_USED)
    reuse = seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf2})
    assert reuse.status_code == 409
    assert reuse.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Cross-user order access rejected
    assert seeded_client.get(f"/api/orders/{order_id}", headers=headers_b).status_code == 404


def test_high_value_double_approval_and_external_mcp_vs_agent_internal(
    seeded_client: TestClient,
) -> None:
    # Qty 6 of a >= 400 INR dish guarantees > 200,000 paise (> INR 2,000)
    headers, _addr_id, _dish_id, _user_id = _setup_user_with_cart(
        seeded_client, min_price_paise=40000, max_price_paise=75000, qty=6
    )
    prev = seeded_client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    assert prev.json()["total_paise"] > 200_000
    assert prev.json()["requires_high_value_confirm"] is True
    conf_id = prev.json()["confirmation_id"]

    # Second approval before first must fail
    assert (
        seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve-high-value", headers=headers).status_code
        == 409
    )

    # First approval alone is not ready_to_place
    a1 = seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers)
    assert a1.status_code == 200
    assert a1.json()["ready_to_place"] is False

    # Placement before second approval must fail
    before_s2 = seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert before_s2.status_code == 409
    assert before_s2.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Second approval completes flow
    a2 = seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve-high-value", headers=headers)
    assert a2.status_code == 200
    assert a2.json()["ready_to_place"] is True

    placed = seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert placed.status_code == 201

    # Test internal agent block & external MCP compatibility at service layer
    headers2, _, _, user2_id = _setup_user_with_cart(
        seeded_client, min_price_paise=40000, max_price_paise=75000, qty=6
    )
    conf_ext = seeded_client.post("/api/orders/preview", headers=headers2).json()["confirmation_id"]

    with get_session_factory()() as session:
        from app.models.user import User

        u2 = session.get(User, user2_id)
        assert u2 is not None
        with pytest.raises(Exception) as agent_exc:
            order_service.place_order(session, u2, confirmation_id=conf_ext, channel="agent_internal")
        assert getattr(agent_exc.value, "code", None) == "AGENT_PLACEMENT_FORBIDDEN"

        # External MCP without challenge issued yet must issue challenge first (even if acknowledge_high_value=True)
        with pytest.raises(Exception) as hv_exc:
            order_service.place_order(
                session, u2, confirmation_id=conf_ext, channel="mcp_external", acknowledge_high_value=True
            )
        assert getattr(hv_exc.value, "code", None) == "HIGH_VALUE_CONFIRMATION_REQUIRED"

        # Second call after challenge is persisted with acknowledge_high_value=True succeeds
        placed_ext = order_service.place_order(
            session, u2, confirmation_id=conf_ext, channel="mcp_external", acknowledge_high_value=True
        )
        assert placed_ext.status == "PLACED"


def test_concurrent_duplicate_placement_creates_single_order(seeded_client: TestClient) -> None:
    headers, _, _, _ = _setup_user_with_cart(seeded_client)
    conf_id = seeded_client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    assert seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers).status_code == 200

    def _try_place():
        return seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id}).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: _try_place(), range(4)))

    assert results.count(201) == 1
    assert results.count(409) == 3


def test_restart_safe_lifecycle_simulator_and_cancellation(seeded_client: TestClient) -> None:
    headers, _, _, _ = _setup_user_with_cart(seeded_client)
    conf_id = seeded_client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers)
    order = seeded_client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id}).json()
    order_id = order["id"]

    # Simulate time progression across restarts (30s per stage)
    fast_settings = Settings(order_stage_interval_seconds=30)
    with get_session_factory()() as session:
        db_order = session.get(Order, order_id)
        assert db_order is not None
        future = db_order.placed_at + timedelta(seconds=130)

        # Concurrent simulator advances must produce exact 5 unique events
        advance_order_lifecycle(session, order_id, now=future, settings=fast_settings)
        advance_order_lifecycle(session, order_id, now=future + timedelta(seconds=60), settings=fast_settings)
        session.commit()

        events = list(
            session.scalars(
                select(OrderEvent).where(OrderEvent.order_id == order_id).order_by(OrderEvent.created_at.asc())
            ).all()
        )
        assert [e.to_status for e in events] == list(LIFECYCLE_SEQUENCE)

    # Delivered order cannot be cancelled
    cancel_delivered = seeded_client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancel_delivered.status_code == 409
    assert cancel_delivered.json()["error"]["code"] == "CANCELLATION_NOT_ALLOWED"

    # Fresh PLACED order can be cancelled and stops progressing
    headers2, _, _, _ = _setup_user_with_cart(seeded_client)
    conf2 = seeded_client.post("/api/orders/preview", headers=headers2).json()["confirmation_id"]
    seeded_client.post(f"/api/orders/confirmations/{conf2}/approve", headers=headers2)
    ord2 = seeded_client.post("/api/orders", headers=headers2, json={"confirmation_id": conf2}).json()["id"]

    cancelled = seeded_client.post(
        f"/api/orders/{ord2}/cancel", headers=headers2, json={"reason": "Changed mind"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    with get_session_factory()() as session:
        advance_order_lifecycle(
            session, ord2, now=datetime.now(UTC) + timedelta(hours=1), settings=fast_settings
        )
        session.commit()
        assert session.get(Order, ord2).status == "CANCELLED"


def test_cookie_refresh_rejects_cross_origin_csrf(seeded_client: TestClient) -> None:
    email = f"csrf-{uuid4().hex[:8]}@example.com"
    pw = "StrongPassword!123"
    reg = seeded_client.post(
        "/api/auth/register",
        json={"email": email, "password": pw},
    )
    assert reg.status_code == 201
    login = seeded_client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    cookie_val = login.cookies.get(get_settings().refresh_cookie_name)
    assert cookie_val is not None

    evil = seeded_client.post(
        "/api/auth/refresh",
        cookies={get_settings().refresh_cookie_name: cookie_val},
        headers={"Origin": "https://evil.attacker.example"},
    )
    assert evil.status_code == 403
    assert evil.json()["error"]["code"] == "CSRF_ORIGIN_DENIED"
