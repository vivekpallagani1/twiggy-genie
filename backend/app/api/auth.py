"""Authentication REST endpoints: register, login, refresh, logout, and me."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import enforce_auth_rate_limit
from app.db.session import get_db
from app.schemas.auth import (
    AuthTokenResponse,
    AuthUserSummary,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path="/api/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path="/api/auth",
    )


def _enforce_cookie_csrf_origin(request: Request) -> None:
    """Validate Origin/Referer on cookie-authenticated refresh/logout requests."""
    settings = get_settings()
    allowed_origins = set(settings.cors_origin_list)
    host = request.headers.get("host")
    if host:
        allowed_origins.add(f"{request.url.scheme}://{host}")

    origin = request.headers.get("origin")
    if origin:
        if origin.rstrip("/") not in {o.rstrip("/") for o in allowed_origins}:
            raise AppError(
                status_code=403,
                code="CSRF_ORIGIN_DENIED",
                message="Cross-origin cookie request rejected.",
            )
        return

    referer = request.headers.get("referer")
    if referer:
        parsed = urlsplit(referer)
        ref_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        if ref_origin not in {o.rstrip("/") for o in allowed_origins}:
            raise AppError(
                status_code=403,
                code="CSRF_ORIGIN_DENIED",
                message="Cross-origin cookie request rejected.",
            )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    request: Request,
    response: Response,
    payload: RegisterRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    enforce_auth_rate_limit(request, bucket="auth:register")
    result = auth_service.register_user(session, payload)
    _set_refresh_cookie(response, result.refresh_token or "")
    if request.headers.get("x-refresh-mode", "").lower() == "cookie":
        result.refresh_token = None
    return result


@router.post("/login", response_model=AuthTokenResponse, status_code=status.HTTP_200_OK)
def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    enforce_auth_rate_limit(request, bucket="auth:login")
    result = auth_service.login_user(session, payload)
    _set_refresh_cookie(response, result.refresh_token or "")
    if request.headers.get("x-refresh-mode", "").lower() == "cookie":
        result.refresh_token = None
    return result


@router.post("/refresh", response_model=AuthTokenResponse, status_code=status.HTTP_200_OK)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = Body(default=None),
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    enforce_auth_rate_limit(request, bucket="auth:refresh")
    settings = get_settings()
    if payload is not None and payload.refresh_token:
        raw_token = payload.refresh_token
    else:
        raw_token = request.cookies.get(settings.refresh_cookie_name)
        if raw_token:
            _enforce_cookie_csrf_origin(request)
    result = auth_service.refresh_session(session, raw_token)
    _set_refresh_cookie(response, result.refresh_token or "")
    if request.headers.get("x-refresh-mode", "").lower() == "cookie":
        result.refresh_token = None
    return result


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = Body(default=None),
    session: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    if payload is not None and payload.refresh_token:
        raw_token = payload.refresh_token
    else:
        raw_token = request.cookies.get(settings.refresh_cookie_name)
        if raw_token:
            _enforce_cookie_csrf_origin(request)
    auth_service.logout_session(session, raw_token)
    _clear_refresh_cookie(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthUserSummary, status_code=status.HTTP_200_OK)
def me(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
) -> AuthUserSummary:
    return auth_service.to_auth_user_summary(principal.user)
