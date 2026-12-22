"""Phase 2 tests for mandatory POST /api/eval/token contract and scope isolation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.normalization import get_city_centroid
from app.core.security import decode_access_token
from app.db.session import get_session_factory
from app.main import create_app
from app.models.user import Address, User
from tests.db_guard import require_test_postgres


@pytest.fixture()
def client() -> TestClient:
    require_test_postgres()
    return TestClient(create_app())


def test_eval_token_contract_creates_isolated_users_and_enforces_scope(
    client: TestClient,
) -> None:
    resp1 = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanuts", "Dairy"],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert resp1.status_code == 200, resp1.text
    body1 = resp1.json()
    assert list(body1.keys()) == ["token"]
    payload1 = decode_access_token(body1["token"])
    assert payload1.scope == "mcp:external"

    resp2 = client.post(
        "/api/eval/token",
        json={
            "diet": "jain",
            "allergens": [],
            "city": "delhi",
        },
    )
    assert resp2.status_code == 200
    payload2 = decode_access_token(resp2.json()["token"])
    assert payload2.scope == "mcp:external"
    assert payload2.user_id != payload1.user_id

    with get_session_factory()() as session:
        u1 = session.get(User, payload1.user_id)
        u2 = session.get(User, payload2.user_id)
        assert u1 is not None and u2 is not None
        assert u1.is_eval_user is True
        assert u1.diet == "veg"
        assert u1.allergens == ["peanut", "dairy"]
        assert u1.city == "Bengaluru"
        assert u1.default_budget_paise == 50_000
        assert u2.default_budget_paise is None
        assert u2.city == "Delhi"

        addr1 = (
            session.query(Address)
            .filter(Address.user_id == u1.id, Address.is_default.is_(True))
            .one()
        )
        expected_lat, expected_lng = get_city_centroid("Bengaluru")
        assert addr1.lat == pytest.approx(expected_lat)
        assert addr1.lng == pytest.approx(expected_lng)

    # Evaluation token (mcp:external) must be rejected on normal account-management endpoints
    eval_headers = {"Authorization": f"Bearer {body1['token']}"}
    assert client.get("/api/auth/me", headers=eval_headers).status_code == 403
    assert client.get("/api/profile", headers=eval_headers).status_code == 403
    assert client.get("/api/addresses", headers=eval_headers).status_code == 403


def test_eval_token_rejects_malformed_profiles(client: TestClient) -> None:
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "invalid", "allergens": [], "city": "Bengaluru"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["unknown_item"], "city": "Bengaluru"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "UnknownCity"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": -1},
        ).status_code
        == 422
    )
