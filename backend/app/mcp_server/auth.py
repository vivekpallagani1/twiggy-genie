"""Per-request Bearer JWT authentication & context isolation for /mcp."""

from __future__ import annotations

import asyncio
import json
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import AppError
from app.core.security import ScopeType, decode_access_token
from app.db.session import get_session_factory
from app.repositories.user_repo import UserRepository

ALLOWED_MCP_SCOPES: tuple[ScopeType, ...] = ("mcp:external", "agent:internal")


@dataclass(frozen=True, slots=True)
class MCPPrincipal:
    user_id: UUID
    scope: ScopeType
    allowed_destructive_ops: tuple[str, ...] = ()


_current_mcp_principal: ContextVar[MCPPrincipal | None] = ContextVar(
    "twiggy_mcp_principal", default=None
)


def get_current_mcp_principal() -> MCPPrincipal:
    principal = _current_mcp_principal.get()
    if principal is None:
        raise AppError(
            status_code=401,
            code="AUTHENTICATION_REQUIRED",
            message="Authenticated MCP principal is missing.",
        )
    return principal


def _verify_active_user(user_id: UUID) -> tuple[bool, int, str, str]:
    with get_session_factory()() as session:
        user = UserRepository(session).get_by_id(user_id)
        if user is None:
            return False, 401, "INVALID_TOKEN", "Authenticated user does not exist."
        if not user.is_active:
            return False, 403, "ACCOUNT_DISABLED", "User account is disabled."
        return True, 200, "", ""


class MCPBearerAuthMiddleware:
    """ASGI middleware authenticating every /mcp request via Bearer JWT."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        auth_header = headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            resp = JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "AUTHENTICATION_REQUIRED",
                        "message": "Bearer authentication token is required for /mcp.",
                    }
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
            await resp(scope, receive, send)
            return

        raw_token = auth_header[7:].strip()
        if not raw_token:
            resp = JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "AUTHENTICATION_REQUIRED",
                        "message": "Bearer token is empty.",
                    }
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
            await resp(scope, receive, send)
            return

        try:
            payload = decode_access_token(raw_token)
        except AppError as exc:
            resp = JSONResponse(
                status_code=exc.status_code,
                content={"error": {"code": exc.code, "message": exc.message}},
                headers=exc.headers or {"WWW-Authenticate": "Bearer"},
            )
            await resp(scope, receive, send)
            return

        if payload.scope not in ALLOWED_MCP_SCOPES:
            resp = JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "INSUFFICIENT_SCOPE",
                        "message": "Token scope is not authorized for /mcp.",
                    }
                },
            )
            await resp(scope, receive, send)
            return

        ok, status_code, err_code, err_msg = await asyncio.to_thread(
            _verify_active_user, payload.user_id
        )
        if not ok:
            resp = JSONResponse(
                status_code=status_code,
                content={"error": {"code": err_code, "message": err_msg}},
            )
            await resp(scope, receive, send)
            return

        token_ctx = _current_mcp_principal.set(
            MCPPrincipal(
                user_id=payload.user_id,
                scope=payload.scope,
                allowed_destructive_ops=payload.allowed_destructive_ops,
            )
        )
        try:
            await self.app(scope, receive, send)
        finally:
            _current_mcp_principal.reset(token_ctx)
