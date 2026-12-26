"""Genie conversational AI REST & SSE streaming endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, Form, Header, Request, UploadFile, status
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
        db,
        user=principal.user,
        session_id=session_id,
        message=payload.message,
        preferred_language=payload.preferred_language,
        app_context=payload.app_context.model_dump() if payload.app_context else None,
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
                db,
                user=principal.user,
                session_id=session_id,
                message=payload.message,
                preferred_language=payload.preferred_language,
                app_context=payload.app_context.model_dump() if payload.app_context else None,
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


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_genie_session(
    session_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    db: Session = Depends(get_db),
) -> None:
    orchestrator.delete_session(db, principal.user, session_id)


_ALLOWED_AUDIO_MIMES = {"audio/webm", "audio/ogg", "audio/wav", "audio/mp4", "audio/mpeg"}
_MAX_TRANSCRIBE_BYTES = 2 * 1024 * 1024  # 2 MB (~20s compressed speech)


@router.post("/transcribe", status_code=status.HTTP_200_OK)
async def transcribe_voice_command(
    audio: UploadFile = File(...),
    language: str = Form(default="en-IN"),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
) -> dict[str, Any]:
    """Transcribe short, intentionally captured voice commands via Gemini without storing audio."""
    _enforce_genie_rate_limit(principal.user.id)

    raw_mime = (audio.content_type or "audio/webm").split(";")[0].strip().lower()
    if raw_mime not in _ALLOWED_AUDIO_MIMES:
        raise AppError(
            status_code=415,
            code="UNSUPPORTED_AUDIO_FORMAT",
            message=f"Unsupported audio format '{raw_mime}'.",
        )

    raw_bytes = await audio.read(_MAX_TRANSCRIBE_BYTES + 1)
    if not raw_bytes:
        raise AppError(status_code=400, code="EMPTY_AUDIO", message="No audio data received.")
    if len(raw_bytes) > _MAX_TRANSCRIBE_BYTES:
        raise AppError(
            status_code=413,
            code="AUDIO_TOO_LARGE",
            message="Voice command clip exceeds 2 MB limit.",
        )

    settings = get_settings()

    from app.agent.providers.groq import is_groq_whisper_in_cooldown, transcribe_audio_with_groq

    if settings.groq_api_key and not is_groq_whisper_in_cooldown():
        try:
            return await transcribe_audio_with_groq(
                raw_bytes=raw_bytes,
                mime_type=raw_mime,
                language=language,
                settings=settings,
            )
        except AppError as exc:
            if exc.code not in ("PROVIDER_RATE_LIMITED", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE"):
                raise

    if not settings.gemini_api_key:
        raise AppError(
            status_code=503,
            code="PROVIDER_UNAVAILABLE",
            message="Voice transcription is not configured.",
        )

    from google import genai
    from google.genai import errors as genai_errors
    from google.genai import types

    from app.agent.providers.gemini import is_gemini_in_cooldown, mark_gemini_cooldown

    if is_gemini_in_cooldown():
        raise AppError(
            status_code=429,
            code="PROVIDER_RATE_LIMITED",
            message="Voice transcription is temporarily unavailable due to AI quota limits. Please use browser speech recognition or type your command.",
        )

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
    )
    prompt = (
        f"Transcribe this short Indian-English food-ordering voice command verbatim (locale: {language}). "
        "Common app terms: Genie Chat, Track and Details, View Menu, Order History, Restaurants, Profile, Cart, Checkout. "
        "Common Indian dish names: Masala Dosa, Paneer Butter Masala, Biryani, Chole Bhature, Idli, Sambar, Dal Makhani. "
        "Preserve exact dish names, restaurant names, numbers, quantities ('two' vs 'three'), currency amounts ('300' vs '3000'), "
        "dietary terms ('veg', 'jain', 'eggetarian', 'nonveg'), allergens ('peanut' vs 'no peanut'), and negations ('do not order', 'don't order'). "
        "If the audio contains only silence, background noise, or unintelligible speech, return an empty string. "
        "Do NOT invent or force unrelated words. Return ONLY the spoken transcript text with no quotes or commentary."
    )
    try:
        resp = await client.aio.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=raw_bytes, mime_type=raw_mime),
                prompt,
            ],
        )
    except genai_errors.APIError as exc:
        status_code = getattr(exc, "code", None)
        if status_code == 429:
            mark_gemini_cooldown(600.0)
            raise AppError(
                status_code=429,
                code="PROVIDER_RATE_LIMITED",
                message="Voice transcription is temporarily unavailable due to AI quota limits. Please use browser speech recognition or type your command.",
            ) from exc
        raise AppError(
            status_code=503,
            code="PROVIDER_UNAVAILABLE",
            message="Voice transcription service is temporarily unavailable.",
        ) from exc
    transcript = (resp.text or "").strip().strip('"').strip("'")
    lowered = transcript.lower()
    if lowered in {"", "[silence]", "(silence)", "[inaudible]", "(inaudible)", "[noise]", "(noise)", "none"}:
        return {"transcript": "", "model": settings.gemini_model, "uncertain": True}
    return {"transcript": transcript, "model": settings.gemini_model, "uncertain": len(transcript) < 2}
