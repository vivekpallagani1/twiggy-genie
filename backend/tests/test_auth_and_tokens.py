"""Phase 2 integration & security tests for authentication, JWT validation, and refresh rotation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.rate_limit import auth_rate_limiter
from app.core.security import create_access_token
from app.db.session import get_session_factory
from app.main import create_app
from app.models.user import RefreshToken, User
from tests.db_guard import require_test_postgres


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    auth_rate_limiter.reset()


@pytest.fixture()
def client() -> TestClient:
    require_test_postgres()
    return TestClient(create_app())


def _unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid4().hex[:10]}@Example.COM"


def test_register_normalizes_email_hashes_argon2id_and_blocks_duplicates(client: TestClient) -> None:
    raw_email = f"  Alice.{uuid4().hex[:8]}@Example.COM "
    resp = client.post(
        "/api/auth/register",
        json={
            "email": raw_email,
            "password": "StrongPassword!123",
            "full_name": "Alice Tester",
            "diet": "veg",
            "allergens": ["peanuts", "Dairy"],
            "city": "bangalore",
            "default_budget_rupees": 450,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["message"] == "Your account has been created successfully. Please log in to continue."
    assert "access_token" not in body
    assert "refresh_token" not in body
    assert body["user"]["email"] == raw_email.strip().lower()
    assert body["user"]["city"] == "Bengaluru"
    assert body["user"]["allergens"] == ["peanut", "dairy"]
    assert body["user"]["default_budget_paise"] == 45000
    assert body["user"]["default_budget_rupees"] == 450
    assert "password_hash" not in body["user"]
    assert "password" not in body["user"]
    assert get_settings().refresh_cookie_name not in resp.cookies

    with get_session_factory()() as session:
        user = session.get(User, body["user"]["id"])
        assert user is not None
        assert user.password_hash.startswith("$argon2id$")
        assert "StrongPassword!123" not in user.password_hash

    # Case-insensitive duplicate registration must be rejected with 409.
    dup = client.post(
        "/api/auth/register",
        json={"email": raw_email.strip().upper(), "password": "StrongPassword!123"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_register_rejects_invalid_email_weak_password_and_scope_escalation(
    client: TestClient,
) -> None:
    bad_email = client.post(
        "/api/auth/register",
        json={"email": "not-an-email", "password": "StrongPassword!123"},
    )
    assert bad_email.status_code == 422

    weak_pw = client.post(
        "/api/auth/register",
        json={"email": _unique_email(), "password": "short"},
    )
    assert weak_pw.status_code == 422

    # Mass-assignment / scope escalation attempt must be rejected.
    escalation = client.post(
        "/api/auth/register",
        json={
            "email": _unique_email(),
            "password": "StrongPassword!123",
            "scope": "mcp:external",
        },
    )
    assert escalation.status_code == 422


def test_login_handles_valid_invalid_unknown_and_disabled_users(client: TestClient) -> None:
    email = _unique_email("login")
    password = "StrongPassword!123"
    reg = client.post("/api/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]

    ok = client.post("/api/auth/login", json={"email": email.lower(), "password": password})
    assert ok.status_code == 200
    access_token = ok.json()["access_token"]

    bad_pw = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!123"})
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    unknown = client.post(
        "/api/auth/login",
        json={"email": _unique_email("missing"), "password": password},
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Disable user in DB and verify both login and existing access token are rejected.
    with get_session_factory()() as session:
        user = session.get(User, user_id)
        assert user is not None
        user.is_active = False
        session.commit()

    disabled_login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert disabled_login.status_code == 401
    assert disabled_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    disabled_me = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert disabled_me.status_code == 403
    assert disabled_me.json()["error"]["code"] == "ACCOUNT_DISABLED"


def test_jwt_validation_rejects_expired_tampered_wrong_claims_and_wrong_scope(
    client: TestClient,
) -> None:
    email = _unique_email("jwt")
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": pw},
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    user_id = login.json()["user"]["id"]
    token = login.json()["access_token"]
    cfg = get_settings()

    me_ok = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_ok.status_code == 200
    assert me_ok.json()["id"] == user_id

    # Expired token
    expired = create_access_token(
        user_id=reg.json()["user"]["id"] if False else __import__("uuid").UUID(user_id),
        scope="user:web",
        expires_delta=timedelta(minutes=-5),
    )
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )

    # Invalid signature / tampered token
    parts = token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.tampered_sig"
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code
        == 401
    )

    # Wrong issuer / wrong audience / wrong token type
    now = datetime.now(UTC)
    for bad_claims in [
        {"iss": "evil-issuer"},
        {"aud": "other-audience"},
        {"typ": "refresh"},
    ]:
        claims = {
            "sub": user_id,
            "iss": cfg.jwt_issuer,
            "aud": cfg.jwt_audience,
            "typ": "access",
            "scope": "user:web",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "jti": str(uuid4()),
            **bad_claims,
        }
        bad_jwt = jwt.encode(claims, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)
        assert (
            client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad_jwt}"}).status_code
            == 401
        )

    # Insufficient scope: agent:internal and mcp:external must be rejected on user:web endpoints
    for scope in ("agent:internal", "mcp:external"):
        scoped_jwt = create_access_token(
            user_id=__import__("uuid").UUID(user_id),
            scope=scope,
        )
        resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {scoped_jwt}"})
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "INSUFFICIENT_SCOPE"


def test_refresh_rotation_reuse_detection_and_logout(client: TestClient) -> None:
    email = _unique_email("rot")
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": pw},
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    user_id = login.json()["user"]["id"]
    refresh_1 = login.json()["refresh_token"]

    # Normal rotation
    rot = client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
    assert rot.status_code == 200
    refresh_2 = rot.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reuse of revoked refresh_1 must trigger family revocation
    reuse = client.post("/api/auth/refresh", json={"refresh_token": refresh_1})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # Even refresh_2 (from the same compromised family) must now be revoked
    after_reuse = client.post("/api/auth/refresh", json={"refresh_token": refresh_2})
    assert after_reuse.status_code == 401

    # New login + logout revokes new family cleanly
    login_resp = client.post(
        "/api/auth/login",
        json={"email": reg.json()["user"]["email"], "password": "StrongPassword!123"},
    )
    assert login_resp.status_code == 200
    refresh_3 = login_resp.json()["refresh_token"]

    logout_resp = client.post("/api/auth/logout", json={"refresh_token": refresh_3})
    assert logout_resp.status_code == 200

    after_logout = client.post("/api/auth/refresh", json={"refresh_token": refresh_3})
    assert after_logout.status_code == 401

    with get_session_factory()() as session:
        tokens = session.query(RefreshToken).filter(RefreshToken.user_id == user_id).all()
        assert len(tokens) >= 3
        assert all(t.revoked_at is not None for t in tokens)


def test_auth_rate_limiting_enforced(client: TestClient) -> None:
    limit = get_settings().auth_rate_limit_max_attempts
    email = _unique_email("ratelimit")
    for _ in range(limit):
        resp = client.post(
            "/api/auth/login", json={"email": email, "password": "WrongPassword!123"}
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/auth/login", json={"email": email, "password": "WrongPassword!123"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
