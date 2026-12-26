"""Phase 2 integration tests for user profiles, allergen/city normalization, and addresses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_session_factory
from app.main import create_app
from app.models.order import Confirmation
from app.models.user import Address
from tests.db_guard import require_test_postgres


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    auth_rate_limiter.reset()


@pytest.fixture()
def client() -> TestClient:
    require_test_postgres()
    return TestClient(create_app())


def _register_user(client: TestClient, prefix: str = "prof") -> tuple[dict[str, str], dict]:
    email = f"{prefix}-{uuid4().hex[:10]}@example.com"
    pw = "StrongPassword!123"
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "full_name": "Profile User",
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "default_budget_rupees": 500,
        },
    )
    assert resp.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, resp.json()["user"]


def test_profile_get_update_diets_allergens_and_version_bump(client: TestClient) -> None:
    assert client.get("/api/profile").status_code == 401
    headers, _user = _register_user(client, "p1")

    get_resp = client.get("/api/profile", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["profile_version"] == 1

    # Test all 4 diets + allergen alias normalization & deduplication + city alias
    for idx, diet in enumerate(["jain", "eggetarian", "nonveg", "veg"], start=2):
        patch_resp = client.patch(
            "/api/profile",
            headers=headers,
            json={
                "diet": diet,
                "allergens": ["Peanuts", "groundnut", "tree nuts", "prawns"],
                "city": "bombay",
                "default_budget_rupees": 650,
            },
        )
        assert patch_resp.status_code == 200, patch_resp.text
        body = patch_resp.json()
        assert body["diet"] == diet
        assert body["allergens"] == ["peanut", "tree_nut", "shellfish"]
        assert body["city"] == "Mumbai"
        assert body["default_budget_paise"] == 65000
        assert body["default_budget_rupees"] == 650
        assert body["profile_version"] == idx

    # Validation rejections
    assert (
        client.patch("/api/profile", headers=headers, json={"diet": "keto"}).status_code == 422
    )
    assert (
        client.patch(
            "/api/profile", headers=headers, json={"allergens": ["unicorn_dust"]}
        ).status_code
        == 422
    )
    assert (
        client.patch("/api/profile", headers=headers, json={"city": "Atlantis"}).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/profile", headers=headers, json={"default_budget_rupees": -10}
        ).status_code
        == 422
    )


def test_addresses_crud_default_swap_version_bump_isolation_and_safe_delete(
    client: TestClient,
) -> None:
    headers_a, user_a = _register_user(client, "addr_a")
    headers_b, _user_b = _register_user(client, "addr_b")

    # Invalid coordinates rejected
    assert (
        client.post(
            "/api/addresses",
            headers=headers_a,
            json={
                "address_line": "123 MG Road",
                "city": "Bengaluru",
                "lat": 95.0,
                "lng": 77.59,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/addresses",
            headers=headers_a,
            json={"address_line": "123 MG Road", "city": "Bengaluru", "lat": 12.97},
        ).status_code
        == 422
    )

    # First address becomes default automatically (with city centroid fallback)
    a1 = client.post(
        "/api/addresses",
        headers=headers_a,
        json={"label": "Home", "address_line": "100 Indiranagar", "city": "bangalore"},
    )
    assert a1.status_code == 201
    addr1 = a1.json()
    assert addr1["is_default"] is True
    assert addr1["city"] == "Bengaluru"
    assert addr1["version"] == 1

    # Second address set as default swaps default transactionally
    a2 = client.post(
        "/api/addresses",
        headers=headers_a,
        json={
            "label": "Work",
            "address_line": "200 Koramangala",
            "city": "Bengaluru",
            "lat": 12.935,
            "lng": 77.624,
            "is_default": True,
        },
    )
    assert a2.status_code == 201
    addr2 = a2.json()
    assert addr2["is_default"] is True

    listed = client.get("/api/addresses", headers=headers_a).json()
    defaults = [a for a in listed if a["is_default"]]
    assert len(defaults) == 1
    assert defaults[0]["id"] == addr2["id"]

    # Cross-user isolation: user B cannot update or delete user A's address
    assert (
        client.patch(
            f"/api/addresses/{addr1['id']}",
            headers=headers_b,
            json={"label": "Hijacked"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/addresses/{addr1['id']}", headers=headers_b).status_code == 404

    # In-place delivery edit bumps version
    upd = client.patch(
        f"/api/addresses/{addr1['id']}",
        headers=headers_a,
        json={"address_line": "101 Indiranagar 100ft Rd"},
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2

    # Unreferenced delete removes row cleanly
    assert client.delete(f"/api/addresses/{addr1['id']}", headers=headers_a).status_code == 204
    remaining = client.get("/api/addresses", headers=headers_a).json()
    assert [a["id"] for a in remaining] == [addr2["id"]]

    # Referenced address (linked to a confirmation) is soft-deleted safely
    with get_session_factory()() as session:
        from app.models.cart import Cart

        cart = Cart(user_id=user_a["id"], restaurant_id="R001", address_id=addr2["id"])
        session.add(cart)
        session.flush()
        conf = Confirmation(
            id=f"cnf_{uuid4().hex}",
            user_id=user_a["id"],
            cart_id=cart.id,
            cart_version=1,
            profile_version=1,
            address_id=addr2["id"],
            address_version=1,
            restaurant_id="R001",
            address_snapshot_json={"city": "Bengaluru"},
            constraints_snapshot_json={},
            snapshot_json={"items": []},
            payload_hash="a" * 64,
            subtotal_paise=10000,
            delivery_fee_paise=0,
            tax_paise=0,
            total_paise=10000,
            requires_high_value_confirm=False,
            status="PENDING",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        session.add(conf)
        session.commit()
        conf_id = conf.id

    del_ref = client.delete(f"/api/addresses/{addr2['id']}", headers=headers_a)
    assert del_ref.status_code == 204
    assert client.get("/api/addresses", headers=headers_a).json() == []

    with get_session_factory()() as session:
        db_addr = session.get(Address, addr2["id"])
        db_conf = session.get(Confirmation, conf_id)
        assert db_addr is not None
        assert db_addr.deleted_at is not None
        assert db_addr.is_default is False
        assert db_conf is not None
        assert db_conf.status == "INVALIDATED"
