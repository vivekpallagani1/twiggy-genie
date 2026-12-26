"""Authentication, refresh-token rotation, logout, and evaluation token services."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.normalization import get_city_centroid, normalize_city
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User
from app.repositories.address_repo import AddressRepository
from app.repositories.user_repo import UserRepository
from app.schemas.auth import (
    AuthTokenResponse,
    AuthUserSummary,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
)


def to_auth_user_summary(user: User) -> AuthUserSummary:
    return AuthUserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        diet=user.diet,
        allergens=list(user.allergens or []),
        city=user.city,
        default_budget_paise=user.default_budget_paise,
        default_budget_rupees=(
            user.default_budget_paise // 100 if user.default_budget_paise is not None else None
        ),
        profile_version=user.profile_version,
        is_eval_user=user.is_eval_user,
        is_active=user.is_active,
        created_at=user.created_at,
    )


def _issue_web_token_pair(
    *,
    session: Session,
    user: User,
    settings: Settings,
    family_id=None,
) -> tuple[AuthTokenResponse, str]:
    repo = UserRepository(session)
    raw_refresh = generate_refresh_token()
    refresh_hash = hash_token(raw_refresh)
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    token_row = repo.create_refresh_token(
        user_id=user.id,
        family_id=family_id or uuid4(),
        token_hash=refresh_hash,
        expires_at=expires_at,
    )
    access_token = create_access_token(
        user_id=user.id,
        scope="user:web",
        settings=settings,
    )
    response = AuthTokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="bearer",
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        scope="user:web",
        user=to_auth_user_summary(user),
    )
    return response, str(token_row.id)


def register_user(session: Session, payload: RegisterRequest) -> RegisterResponse:
    repo = UserRepository(session)

    if repo.get_by_email(payload.email) is not None:
        raise AppError(
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email already exists.",
        )

    budget_paise = (
        payload.default_budget_rupees * 100
        if payload.default_budget_rupees is not None
        else None
    )
    password_hash = hash_password(payload.password)

    try:
        user = repo.create_user(
            email=payload.email,
            password_hash=password_hash,
            full_name=payload.full_name,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            default_budget_paise=budget_paise,
            is_eval_user=False,
        )
        repo.write_audit_log(
            user_id=user.id,
            action="AUTH_REGISTER",
            channel="web",
            outcome="ALLOW",
            resource_type="user",
            resource_id=str(user.id),
        )
        session.commit()
        return RegisterResponse(
            message="Your account has been created successfully. Please log in to continue.",
            user=to_auth_user_summary(user),
        )
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email already exists.",
        ) from exc


def login_user(session: Session, payload: LoginRequest) -> AuthTokenResponse:
    settings = get_settings()
    repo = UserRepository(session)
    user = repo.get_by_email(payload.email)

    if user is None or not verify_password(payload.password, user.password_hash):
        repo.write_audit_log(
            user_id=user.id if user is not None else None,
            action="AUTH_LOGIN_FAILED",
            channel="web",
            outcome="DENY",
            detail={"reason": "invalid_credentials"},
        )
        session.commit()
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        repo.write_audit_log(
            user_id=user.id,
            action="AUTH_LOGIN_FAILED",
            channel="web",
            outcome="DENY",
            detail={"reason": "account_disabled"},
        )
        session.commit()
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_response, _ = _issue_web_token_pair(session=session, user=user, settings=settings)
    repo.write_audit_log(
        user_id=user.id,
        action="AUTH_LOGIN_SUCCESS",
        channel="web",
        outcome="ALLOW",
        resource_type="user",
        resource_id=str(user.id),
    )
    session.commit()
    return token_response


def refresh_session(session: Session, raw_refresh_token: str | None) -> AuthTokenResponse:
    if not raw_refresh_token:
        raise AppError(
            status_code=401,
            code="MISSING_REFRESH_TOKEN",
            message="Refresh token is required.",
        )

    settings = get_settings()
    repo = UserRepository(session)
    token_hash = hash_token(raw_refresh_token)
    token_row = repo.get_refresh_token_for_update(token_hash)

    if token_row is None:
        raise AppError(
            status_code=401,
            code="INVALID_REFRESH_TOKEN",
            message="Invalid refresh token.",
        )

    now = datetime.now(UTC)

    # Reuse detection: if an already-revoked refresh token is presented again,
    # revoke the entire token family immediately and deny access.
    if token_row.revoked_at is not None:
        revoked_count = repo.revoke_token_family(token_row.family_id, now)
        repo.write_audit_log(
            user_id=token_row.user_id,
            action="REFRESH_TOKEN_REUSE",
            channel="web",
            outcome="DENY",
            resource_type="refresh_token",
            resource_id=str(token_row.id),
            detail={"family_id": str(token_row.family_id), "revoked_count": revoked_count},
        )
        session.commit()
        raise AppError(
            status_code=401,
            code="REFRESH_TOKEN_REUSED",
            message="Refresh token reuse detected. Session family revoked.",
        )

    if token_row.expires_at <= now:
        token_row.revoked_at = now
        session.commit()
        raise AppError(
            status_code=401,
            code="REFRESH_TOKEN_EXPIRED",
            message="Refresh token has expired.",
        )

    user = repo.get_by_id(token_row.user_id)
    if user is None or not user.is_active:
        repo.revoke_token_family(token_row.family_id, now)
        session.commit()
        raise AppError(
            status_code=401,
            code="ACCOUNT_DISABLED",
            message="User account is disabled or unavailable.",
        )

    new_response, new_token_id = _issue_web_token_pair(
        session=session,
        user=user,
        settings=settings,
        family_id=token_row.family_id,
    )
    token_row.revoked_at = now
    from uuid import UUID

    token_row.replaced_by_id = UUID(new_token_id)

    repo.write_audit_log(
        user_id=user.id,
        action="AUTH_REFRESH_ROTATED",
        channel="web",
        outcome="ALLOW",
        resource_type="refresh_token",
        resource_id=new_token_id,
    )
    session.commit()
    return new_response


def logout_session(session: Session, raw_refresh_token: str | None) -> None:
    if not raw_refresh_token:
        return

    repo = UserRepository(session)
    token_hash = hash_token(raw_refresh_token)
    token_row = repo.get_refresh_token_for_update(token_hash)
    if token_row is None:
        return

    now = datetime.now(UTC)
    revoked_count = repo.revoke_token_family(token_row.family_id, now)
    repo.write_audit_log(
        user_id=token_row.user_id,
        action="AUTH_LOGOUT",
        channel="web",
        outcome="ALLOW",
        resource_type="refresh_token",
        resource_id=str(token_row.id),
        detail={"revoked_count": revoked_count},
    )
    session.commit()


def create_eval_user_and_token(
    session: Session, payload: EvalTokenRequest
) -> EvalTokenResponse:
    """Create a fresh isolated evaluation user + default city-center address and issue mcp:external JWT."""
    settings = get_settings()
    user_repo = UserRepository(session)
    addr_repo = AddressRepository(session)

    canonical_city = normalize_city(payload.city)
    lat, lng = get_city_centroid(canonical_city)
    budget_paise = payload.budget * 100 if payload.budget is not None else None

    eval_email = f"eval-{uuid4().hex}@eval.twiggy.local"
    random_secret = secrets.token_urlsafe(32)

    user = user_repo.create_user(
        email=eval_email,
        password_hash=hash_password(random_secret),
        full_name="Eval User",
        diet=payload.diet,
        allergens=payload.allergens,
        city=canonical_city,
        default_budget_paise=budget_paise,
        is_eval_user=True,
    )

    addr_repo.create_address(
        user_id=user.id,
        label="Eval Default",
        address_line=f"{canonical_city} City Center (Eval Default)",
        city=canonical_city,
        lat=lat,
        lng=lng,
        is_default=True,
    )

    token = create_access_token(
        user_id=user.id,
        scope="mcp:external",
        settings=settings,
    )

    user_repo.write_audit_log(
        user_id=user.id,
        action="EVAL_TOKEN_ISSUED",
        channel="eval",
        outcome="ALLOW",
        resource_type="user",
        resource_id=str(user.id),
        detail={"city": canonical_city, "diet": payload.diet, "scope": "mcp:external"},
    )
    session.commit()
    return EvalTokenResponse(token=token)
