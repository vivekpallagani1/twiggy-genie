"""Genie conversational AI REST & SSE streaming endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agent import orchestrator
from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_db
from app.schemas.genie import (
    AgentEventOut,
    ApproveSessionRequest,
    ChatMessageOut,
    CreateSessionRequest,
    SendMessageRequest,
    SendMessageResponse,
    SessionApprovalResponse,
    SessionDetailOut,
    SessionSummaryOut,
)

router = APIRouter(prefix="/api/genie", tags=["genie"])


def _enforce_genie_rate_limit(user_id: UUID) -> None:
    settings = get_settings()
    auth_rate_limiter.check(
        bucket="genie:chat",
        client_key=str(user_id),
        max_attempts=settings.genie_rate_limit_max_attempts,
        window_seconds=settings.genie_rate_limit_window_seconds,
    )


def _to_session_summary(s) -> SessionSummaryOut:
    return SessionSummaryOut(
        id=s.id,
        title=s.title,
        context=dict(s.context_json or {}),
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


@router.post("/sessions", response_model=SessionSummaryOut, status_code=status.HTTP_201_CREATED)
def create_genie_session(
    payload: CreateSessionRequest | None = Body(default=None),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SessionSummaryOut:
    created = orchestrator.create_session(
        db, principal.user, title=payload.title if payload else None
    )
    return _to_session_summary(created)


@router.get("/sessions", response_model=list[SessionSummaryOut], status_code=status.HTTP_200_OK)
def list_genie_sessions(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> list[SessionSummaryOut]:
    return [_to_session_summary(s) for s in orchestrator.list_sessions(db, principal.user)]


@router.get(
    "/sessions/{session_id}", response_model=SessionDetailOut, status_code=status.HTTP_200_OK
)
def get_genie_session(
    session_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SessionDetailOut:
    s, msgs = orchestrator.get_session_detail(db, principal.user, session_id)
    return SessionDetailOut(
        session=_to_session_summary(s),
        messages=[
            ChatMessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                tool_calls=m.tool_calls_json,
                tool_results=m.tool_results_json,
                metadata=m.metadata_json,
                created_at=m.created_at,
            )
            for m in msgs
        ],
    )


@router.post(
    "/sessions/{session_id}/messages",
    response_model=SendMessageResponse,
    status_code=status.HTTP_200_OK,
)
async def send_genie_message(
    session_id: UUID,
    payload: SendMessageRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SendMessageResponse:
    _enforce_genie_rate_limit(principal.user.id)
    result = await orchestrator.run_genie_turn(
        db, user=principal.user, session_id=session_id, message=payload.message
    )
    return SendMessageResponse(
        session_id=result.session_id,
        message_id=result.message_id,
        reply=result.reply,
        tool_calls=result.tool_calls,
        tool_results=result.tool_results,
        context=result.context,
        metadata=result.metadata,
        events=[AgentEventOut(id=e.id, event=e.event, data=e.data) for e in result.events],
    )


@router.post("/sessions/{session_id}/stream", status_code=status.HTTP_200_OK)
async def stream_genie_message(
    request: Request,
    session_id: UUID,
    payload: SendMessageRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    _enforce_genie_rate_limit(principal.user.id)

    async def _event_generator() -> AsyncIterator[str]:
        try:
            async for ev in orchestrator.stream_genie_turn(
                db, user=principal.user, session_id=session_id, message=payload.message
            ):
                if await request.is_disconnected():
                    break
                data_json = json.dumps(ev.data)
                yield f"id: {ev.id}\nevent: {ev.event}\ndata: {data_json}\n\n"
        except AppError as exc:
            err_json = json.dumps({"code": exc.code, "message": exc.message})
            yield f"event: error\ndata: {err_json}\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/sessions/{session_id}/approve",
    response_model=SessionApprovalResponse,
    status_code=status.HTTP_200_OK,
)
def approve_genie_order(
    session_id: UUID,
    payload: ApproveSessionRequest | None = Body(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SessionApprovalResponse:
    res = orchestrator.approve_session_order(
        db,
        user=principal.user,
        session_id=session_id,
        expected_confirmation_id=payload.confirmation_id if payload else None,
        idempotency_key=idempotency_key,
    )
    return SessionApprovalResponse(**res)


@router.post(
    "/sessions/{session_id}/approve-high-value",
    response_model=SessionApprovalResponse,
    status_code=status.HTTP_200_OK,
)
def approve_genie_high_value(
    session_id: UUID,
    payload: ApproveSessionRequest | None = Body(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SessionApprovalResponse:
    res = orchestrator.approve_session_high_value(
        db,
        user=principal.user,
        session_id=session_id,
        expected_confirmation_id=payload.confirmation_id if payload else None,
        idempotency_key=idempotency_key,
    )
    return SessionApprovalResponse(**res)


@router.delete(
    "/sessions/{session_id}/constraints",
    response_model=SessionSummaryOut,
    status_code=status.HTTP_200_OK,
)
def reset_genie_constraints(
    session_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> SessionSummaryOut:
    updated = orchestrator.reset_session_constraints(db, principal.user, session_id)
    return _to_session_summary(updated)
