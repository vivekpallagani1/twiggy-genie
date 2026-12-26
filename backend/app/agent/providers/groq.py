"""Groq OpenAI-compatible LLM provider and Whisper transcription with bounded cooldown."""

from __future__ import annotations

import json
import time
from typing import Any
from uuid import uuid4

import httpx

from app.agent.providers.base import (
    ProviderResponse,
    ProviderUsage,
    ToolCallRequest,
    ToolDeclaration,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError

_GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
_GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

_GROQ_CHAT_COOLDOWN_UNTIL: float = 0.0
_GROQ_WHISPER_COOLDOWN_UNTIL: float = 0.0
_GROQ_FALLBACK_MODELS: tuple[str, ...] = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")


def is_groq_in_cooldown() -> bool:
    return time.monotonic() < _GROQ_CHAT_COOLDOWN_UNTIL


def mark_groq_cooldown(seconds: float = 120.0) -> None:
    global _GROQ_CHAT_COOLDOWN_UNTIL
    _GROQ_CHAT_COOLDOWN_UNTIL = max(_GROQ_CHAT_COOLDOWN_UNTIL, time.monotonic() + seconds)


def clear_groq_cooldown() -> None:
    global _GROQ_CHAT_COOLDOWN_UNTIL, _GROQ_WHISPER_COOLDOWN_UNTIL
    _GROQ_CHAT_COOLDOWN_UNTIL = 0.0
    _GROQ_WHISPER_COOLDOWN_UNTIL = 0.0


def is_groq_whisper_in_cooldown() -> bool:
    return time.monotonic() < _GROQ_WHISPER_COOLDOWN_UNTIL


def mark_groq_whisper_cooldown(seconds: float = 120.0) -> None:
    global _GROQ_WHISPER_COOLDOWN_UNTIL
    _GROQ_WHISPER_COOLDOWN_UNTIL = max(_GROQ_WHISPER_COOLDOWN_UNTIL, time.monotonic() + seconds)


def _convert_tools_to_openai(tools: list[ToolDeclaration]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in tools:
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters_schema or {"type": "object", "properties": {}},
                },
            }
        )
    return out


class GroqProvider:
    """Async Groq Chat Completions provider with tool calling and bounded cooldown."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.groq_api_key or not self._settings.groq_api_key.strip():
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message="Groq API key is not configured.",
            )
        self._api_key = self._settings.groq_api_key.strip()
        self._model = self._settings.groq_model

    def _build_messages(
        self, system_instruction: str, messages: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system_instruction}]
        for msg in messages:
            role = msg.get("role", "user")
            if role == "tool_results":
                for item in msg.get("results", []):
                    out.append(
                        {
                            "role": "tool",
                            "tool_call_id": str(item.get("id") or f"tc_{uuid4().hex[:8]}"),
                            "name": str(item.get("name") or ""),
                            "content": json.dumps(item.get("result") or {}),
                        }
                    )
            elif role == "assistant_tool_calls":
                tcs = []
                for tc in msg.get("tool_calls", []):
                    tcs.append(
                        {
                            "id": str(tc.get("id") or f"tc_{uuid4().hex[:8]}"),
                            "type": "function",
                            "function": {
                                "name": str(tc.get("name") or ""),
                                "arguments": json.dumps(tc.get("arguments") or {}),
                            },
                        }
                    )
                entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": msg.get("text") or None,
                }
                if tcs:
                    entry["tool_calls"] = tcs
                out.append(entry)
            else:
                out.append(
                    {
                        "role": "assistant" if role == "assistant" else "user",
                        "content": str(msg.get("content", "")),
                    }
                )
        return out

    async def generate(
        self,
        *,
        system_instruction: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDeclaration],
        timeout_seconds: int,
    ) -> ProviderResponse:
        if is_groq_in_cooldown():
            raise AppError(
                status_code=429,
                code="PROVIDER_RATE_LIMITED",
                message="Groq API quota cooldown active.",
            )

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": self._build_messages(system_instruction, messages),
            "temperature": 0.2,
        }
        if tools:
            payload["tools"] = _convert_tools_to_openai(tools)
            payload["tool_choice"] = "auto"

        candidate_models = [self._model] + [m for m in _GROQ_FALLBACK_MODELS if m != self._model]
        res: httpx.Response | None = None
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=float(timeout_seconds)) as client:
                for idx, candidate_model in enumerate(candidate_models):
                    payload["model"] = candidate_model
                    res = await client.post(
                        _GROQ_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    if res.status_code == 404 and idx < len(candidate_models) - 1:
                        continue
                    self._model = candidate_model
                    break
        except httpx.TimeoutException as exc:
            raise AppError(
                status_code=504,
                code="PROVIDER_TIMEOUT",
                message="Groq provider timed out while generating a response.",
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message="Groq provider connection failed.",
            ) from exc

        latency_ms = int((time.monotonic() - start) * 1000)

        if res.status_code == 429:
            mark_groq_cooldown(120.0)
            raise AppError(
                status_code=429,
                code="PROVIDER_RATE_LIMITED",
                message="Groq API rate limit or quota exceeded.",
            )
        if res.status_code in (401, 403):
            mark_groq_cooldown(300.0)
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message="Groq API authentication failed.",
            )
        if res.status_code >= 500:
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message="Groq API upstream error.",
            )
        if res.status_code == 404:
            mark_groq_cooldown(300.0)
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message=f"Groq model '{self._model}' is unavailable for this API key.",
            )
        if res.status_code >= 400:
            raise AppError(
                status_code=502,
                code="PROVIDER_ERROR",
                message="Groq API rejected the request.",
            )

        data = res.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        text = str(msg.get("content") or "").strip()

        parsed_calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except ValueError:
                args = {}
            parsed_calls.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"tc_{uuid4().hex[:12]}"),
                    name=str(fn.get("name") or ""),
                    arguments=args if isinstance(args, dict) else {},
                )
            )

        usage_raw = data.get("usage") or {}
        in_tok = int(usage_raw.get("prompt_tokens") or 0)
        out_tok = int(usage_raw.get("completion_tokens") or 0)
        tot_tok = int(usage_raw.get("total_tokens") or (in_tok + out_tok))
        return ProviderResponse(
            text=text,
            tool_calls=parsed_calls,
            usage=ProviderUsage(
                model=str(data.get("model") or self._model),
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=tot_tok,
                estimated_cost_usd=None,
            ),
            latency_ms=latency_ms,
        )


async def transcribe_audio_with_groq(
    *,
    raw_bytes: bytes,
    mime_type: str,
    language: str,
    settings: Settings,
) -> dict[str, Any]:
    """Transcribe short English voice command using Groq Whisper."""
    if not settings.groq_api_key or not settings.groq_api_key.strip():
        raise AppError(
            status_code=503,
            code="PROVIDER_UNAVAILABLE",
            message="Groq transcription is not configured.",
        )
    if is_groq_whisper_in_cooldown():
        raise AppError(
            status_code=429,
            code="PROVIDER_RATE_LIMITED",
            message="Groq Whisper quota cooldown active.",
        )

    ext = "webm" if "webm" in mime_type else "ogg" if "ogg" in mime_type else "wav" if "wav" in mime_type else "mp3"
    lang_code = "en"
    files = {"file": (f"command.{ext}", raw_bytes, mime_type)}
    data = {
        "model": settings.groq_whisper_model,
        "language": lang_code,
        "response_format": "verbose_json",
        "temperature": "0",
        "prompt": (
            "Indian English food ordering commands: Hey Genie, Order chicken biryani under 300, "
            "Masala Dosa, Mysore Masala Dosa, Paneer Butter Masala, Idli Sambar, Dal Makhani, "
            "Show me that dish, Open my cart, Open my profile, Open Genie Chat, Preview my order, "
            "Confirm my order, Track my order, Go idle, Make it two, Yeah, Wait."
        ),
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                _GROQ_TRANSCRIBE_URL,
                headers={"Authorization": f"Bearer {settings.groq_api_key.strip()}"},
                files=files,
                data=data,
            )
    except httpx.TimeoutException as exc:
        raise AppError(
            status_code=504,
            code="PROVIDER_TIMEOUT",
            message="Groq Whisper transcription timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        raise AppError(
            status_code=503,
            code="PROVIDER_UNAVAILABLE",
            message="Groq Whisper connection failed.",
        ) from exc

    if res.status_code == 429:
        mark_groq_whisper_cooldown(120.0)
        raise AppError(
            status_code=429,
            code="PROVIDER_RATE_LIMITED",
            message="Groq Whisper rate limit exceeded.",
        )
    if res.status_code >= 400:
        raise AppError(
            status_code=503,
            code="PROVIDER_UNAVAILABLE",
            message="Groq Whisper transcription unavailable.",
        )

    body = res.json()
    transcript = str(body.get("text") or "").strip().strip('"').strip("'")
    segments = body.get("segments") or []
    uncertain = len(transcript) < 2
    if segments and isinstance(segments, list):
        max_no_speech = max(float(s.get("no_speech_prob") or 0.0) for s in segments)
        min_logprob = min(float(s.get("avg_logprob") or 0.0) for s in segments)
        max_comp = max(float(s.get("compression_ratio") or 1.0) for s in segments)
        if max_no_speech > 0.6 or min_logprob < -1.0 or max_comp > 2.4:
            uncertain = True
            transcript = ""
    low_t = transcript.lower().strip(".!? ")
    if low_t in {"thank you", "thanks for watching", "subscribe", "you", "silence"}:
        uncertain = True
        transcript = ""
    return {
        "transcript": transcript,
        "model": settings.groq_whisper_model,
        "provider": "groq",
        "uncertain": uncertain,
    }
