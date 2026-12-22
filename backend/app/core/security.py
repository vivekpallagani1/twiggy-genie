"""Cryptographic password hashing, opaque refresh tokens, and strict JWT verification."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError

from app.core.config import Settings, get_settings
from app.core.errors import AppError

ScopeType = Literal["user:web", "mcp:external", "agent:internal"]
ALLOWED_SCOPES: tuple[ScopeType, ...] = ("user:web", "mcp:external", "agent:internal")
ALLOWED_JWT_ALGORITHMS: tuple[str, ...] = ("HS256",)

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_password_hasher = PasswordHasher()


@dataclass(frozen=True, slots=True)
class TokenPayload:
    user_id: UUID
    scope: ScopeType
    token_type: str
    issuer: str
    audience: str
    expires_at: datetime
    jti: str
    allowed_destructive_ops: tuple[str, ...] = ()


def validate_password_strength(password: str) -> str:
    """Validate password length bounds (8..128) without logging or echoing the secret."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.")
    if password.strip() == "":
        raise ValueError("Password cannot be blank.")
    return password


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return bool(_password_hasher.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_refresh_token() -> str:
    """Generate a cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str) -> str:
    """Compute a deterministic SHA-256 hex digest for storing opaque tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: UUID,
    scope: ScopeType,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
    allowed_destructive_ops: tuple[str, ...] = (),
) -> str:
    """Mint a short-lived server-signed JWT access token with a server-controlled scope."""
    if scope not in ALLOWED_SCOPES:
        raise ValueError(f"Invalid scope {scope!r}.")
    cfg = settings or get_settings()
    if cfg.jwt_algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise ValueError(f"Disallowed JWT algorithm: {cfg.jwt_algorithm!r}.")

    now = datetime.now(UTC)
    exp = now + (expires_delta or timedelta(minutes=cfg.access_token_expire_minutes))
    payload: dict[str, object] = {
        "sub": str(user_id),
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
        "typ": "access",
        "scope": scope,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid4()),
    }
    if scope == "agent:internal" and allowed_destructive_ops:
        payload["dops"] = list(allowed_destructive_ops)
    return str(jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm))


def decode_access_token(token: str, settings: Settings | None = None) -> TokenPayload:
    """Decode and strictly validate a JWT access token."""
    cfg = settings or get_settings()
    try:
        claims = jwt.decode(
            token,
            cfg.jwt_secret_key,
            algorithms=list(ALLOWED_JWT_ALGORITHMS),
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "typ", "scope", "jti"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except InvalidTokenError as exc:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    token_type = claims.get("typ")
    scope = claims.get("scope")
    sub = claims.get("sub")
    jti = claims.get("jti")
    exp_raw = claims.get("exp")

    if token_type != "access" or scope not in ALLOWED_SCOPES or not isinstance(jti, str):
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid authentication token claims.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = UUID(str(sub))
        expires_at = datetime.fromtimestamp(int(exp_raw), tz=UTC)
    except (ValueError, TypeError) as exc:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid authentication token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    raw_dops = claims.get("dops")
    dops: tuple[str, ...] = (
        tuple(str(x) for x in raw_dops)
        if scope == "agent:internal" and isinstance(raw_dops, list)
        else ()
    )

    return TokenPayload(
        user_id=user_id,
        scope=scope,
        token_type=token_type,
        issuer=str(claims["iss"]),
        audience=str(claims["aud"]),
        expires_at=expires_at,
        jti=jti,
        allowed_destructive_ops=dops,
    )
