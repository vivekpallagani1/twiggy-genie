"""Centralized FastAPI authentication and scope-based authorization dependencies."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import ScopeType, TokenPayload, decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.repositories.user_repo import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    user: User
    token: TokenPayload


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    """Authenticate Bearer JWT and resolve the authoritative User record from PostgreSQL."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            status_code=401,
            code="AUTHENTICATION_REQUIRED",
            message="Bearer authentication token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user = UserRepository(session).get_by_id(payload.user_id)
    if user is None:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Authenticated user does not exist.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise AppError(
            status_code=403,
            code="ACCOUNT_DISABLED",
            message="User account is disabled.",
        )

    return AuthenticatedPrincipal(user=user, token=payload)


def require_scopes(*allowed_scopes: ScopeType, allow_eval_user: bool = True):
    """Dependency factory enforcing server-controlled JWT scopes."""

    def _dependency(
        principal: AuthenticatedPrincipal = Depends(get_current_principal),
    ) -> AuthenticatedPrincipal:
        if principal.token.scope not in allowed_scopes:
            raise AppError(
                status_code=403,
                code="INSUFFICIENT_SCOPE",
                message="Token scope is not authorized for this endpoint.",
            )
        if not allow_eval_user and principal.user.is_eval_user:
            raise AppError(
                status_code=403,
                code="EVAL_USER_FORBIDDEN",
                message="Evaluation accounts cannot access this endpoint.",
            )
        return principal

    return _dependency


# Standard web user dependency: blocks mcp:external, agent:internal, and eval users.
require_web_user = require_scopes("user:web", allow_eval_user=False)
