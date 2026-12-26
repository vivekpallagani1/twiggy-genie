"""Google Gen AI (google-genai) provider with schema conversion, retries, and usage tracking."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import uuid4

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.agent.providers.base import (
    ProviderResponse,
    ProviderUsage,
    ToolCallRequest,
    ToolDeclaration,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError

# Approximate public Flash-tier per-1M token rates (USD) for observability estimates only.
_ESTIMATED_RATES_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.075, 0.30),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.075, 0.30),
    "gemini-2.5-flash": (0.15, 0.60),
}


def _estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    for prefix, (in_rate, out_rate) in _ESTIMATED_RATES_PER_1M.items():
        if model.startswith(prefix):
            return round((input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0, 8)
    return None


def _convert_json_schema_to_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON Schema (including Pydantic anyOf nullable unions) to Gemini Schema dict."""
    if not isinstance(schema, dict):
        return {"type": "STRING"}

    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        has_null = any(s.get("type") == "null" for s in schema["anyOf"])
        base = _convert_json_schema_to_gemini(non_null[0]) if non_null else {"type": "STRING"}
        if has_null:
            base["nullable"] = True
        if "description" in schema and "description" not in base:
            base["description"] = schema["description"]
        return base

    raw_type = str(schema.get("type", "string")).upper()
    type_map = {
        "STRING": "STRING",
        "INTEGER": "INTEGER",
        "NUMBER": "NUMBER",
        "BOOLEAN": "BOOLEAN",
        "ARRAY": "ARRAY",
        "OBJECT": "OBJECT",
    }
    out: dict[str, Any] = {"type": type_map.get(raw_type, "STRING")}
    if "description" in schema:
        out["description"] = str(schema["description"])
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = [str(v) for v in schema["enum"]]
    if "minimum" in schema:
        out["minimum"] = schema["minimum"]
    if "maximum" in schema:
        out["maximum"] = schema["maximum"]

    if out["type"] == "OBJECT":
        props = schema.get("properties") or {}
        out["properties"] = {
            k: _convert_json_schema_to_gemini(v) for k, v in props.items()
        }
        if "required" in schema and isinstance(schema["required"], list):
            out["required"] = list(schema["required"])
    elif out["type"] == "ARRAY":
        items = schema.get("items") or {"type": "string"}
        out["items"] = _convert_json_schema_to_gemini(items)

    return out


_DECL_CACHE: dict[tuple[str, ...], list[types.FunctionDeclaration]] = {}

# Bounded in-process cooldown when Gemini returns 429 RESOURCE_EXHAUSTED so we don't
# repeatedly hammer an exhausted quota or stall requests for 20-30s.
_GEMINI_COOLDOWN_UNTIL: float = 0.0


def is_gemini_in_cooldown() -> bool:
    return time.monotonic() < _GEMINI_COOLDOWN_UNTIL


def mark_gemini_cooldown(seconds: float = 300.0) -> None:
    global _GEMINI_COOLDOWN_UNTIL
    _GEMINI_COOLDOWN_UNTIL = max(_GEMINI_COOLDOWN_UNTIL, time.monotonic() + seconds)


def clear_gemini_cooldown() -> None:
    global _GEMINI_COOLDOWN_UNTIL
    _GEMINI_COOLDOWN_UNTIL = 0.0


def convert_tools_to_gemini_declarations(
    tools: list[ToolDeclaration],
) -> list[types.FunctionDeclaration]:
    cache_key = tuple(f"{t.name}:{hash(str(t.parameters_schema))}" for t in tools)
    cached = _DECL_CACHE.get(cache_key)
    if cached is not None:
        return cached
    declarations: list[types.FunctionDeclaration] = []
    for tool in tools:
        converted_schema = _convert_json_schema_to_gemini(tool.parameters_schema)
        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description,
                parameters=converted_schema,
            )
        )
    if len(_DECL_CACHE) < 64:
        _DECL_CACHE[cache_key] = declarations
    return declarations


class GeminiProvider:
    """Official google-genai Flash/Flash-Lite provider with bounded retries and timeouts."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.gemini_api_key or not self._settings.gemini_api_key.strip():
            raise AppError(
                status_code=503,
                code="PROVIDER_UNAVAILABLE",
                message="Gemini API key is not configured. Set GEMINI_API_KEY to enable Genie chat.",
            )
        self._client = genai.Client(
            api_key=self._settings.gemini_api_key.strip(),
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
        )
        self._model = self._settings.gemini_model

    def _build_contents(self, messages: list[dict[str, Any]]) -> list[types.Content]:
        contents: list[types.Content] = []
        for msg in messages:
            role = msg.get("role", "user")
            if role == "tool_results":
                parts = [
                    types.Part.from_function_response(
                        name=item["name"],
                        response={"result": item["result"]},
                    )
                    for item in msg.get("results", [])
                ]
                contents.append(types.Content(role="user", parts=parts))
            elif role == "assistant_tool_calls":
                parts = []
                if msg.get("text"):
                    parts.append(types.Part.from_text(text=msg["text"]))
                for tc in msg.get("tool_calls", []):
                    part_kwargs: dict[str, Any] = {
                        "function_call": types.FunctionCall(
                            name=tc["name"],
                            args=tc.get("arguments") or {},
                        )
                    }
                    if tc.get("thought_signature") is not None:
                        part_kwargs["thought_signature"] = tc["thought_signature"]
                    parts.append(types.Part(**part_kwargs))
                contents.append(types.Content(role="model", parts=parts))
            else:
                gemini_role = "model" if role == "assistant" else "user"
                contents.append(
                    types.Content(
                        role=gemini_role,
                        parts=[types.Part.from_text(text=str(msg.get("content", "")))],
                    )
                )
        return contents

    async def generate(
        self,
        *,
        system_instruction: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDeclaration],
        timeout_seconds: int,
    ) -> ProviderResponse:
        declarations = convert_tools_to_gemini_declarations(tools)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            temperature=0.2,
        )
        contents = self._build_contents(messages)

        if is_gemini_in_cooldown():
            raise AppError(
                status_code=429,
                code="PROVIDER_RATE_LIMITED",
                message="Gemini API quota cooldown active; using deterministic fallback.",
            )

        max_attempts = 2
        last_exc: Exception | None = None
        start = time.monotonic()

        for attempt in range(max_attempts):
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._client.models.generate_content,
                        model=self._model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=timeout_seconds,
                )
                latency_ms = int((time.monotonic() - start) * 1000)
                return self._parse_response(response, latency_ms)
            except TimeoutError as exc:
                raise AppError(
                    status_code=504,
                    code="PROVIDER_TIMEOUT",
                    message="LLM provider timed out while generating a response.",
                ) from exc
            except genai_errors.APIError as exc:
                last_exc = exc
                status_code = getattr(exc, "code", None)
                if status_code == 429:
                    msg_low = str(exc).lower()
                    cooldown_s = 600.0 if ("perday" in msg_low or "per day" in msg_low or "resource_exhausted" in msg_low) else 60.0
                    mark_gemini_cooldown(cooldown_s)
                    raise AppError(
                        status_code=429,
                        code="PROVIDER_RATE_LIMITED",
                        message="Gemini API quota or rate limit exceeded. Please retry shortly.",
                    ) from exc
                if status_code in (500, 502, 503, 504) and attempt < max_attempts - 1:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise AppError(
                    status_code=502,
                    code="PROVIDER_ERROR",
                    message="Gemini API returned an upstream error.",
                ) from exc

        raise AppError(
            status_code=502,
            code="PROVIDER_ERROR",
            message="Gemini API failed after bounded retries.",
        ) from last_exc

    def _parse_response(self, response: Any, latency_ms: int) -> ProviderResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []

        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in candidates[0].content.parts or []:
                if getattr(part, "text", None):
                    text_parts.append(str(part.text))
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    tool_calls.append(
                        ToolCallRequest(
                            id=f"tc_{uuid4().hex[:12]}",
                            name=str(fc.name),
                            arguments=dict(fc.args or {}),
                            thought_signature=getattr(part, "thought_signature", None),
                        )
                    )

        usage_meta = getattr(response, "usage_metadata", None)
        in_tok = int(getattr(usage_meta, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(usage_meta, "candidates_token_count", 0) or 0)
        tot_tok = int(getattr(usage_meta, "total_token_count", 0) or (in_tok + out_tok))
        usage = ProviderUsage(
            model=self._model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            estimated_cost_usd=_estimate_cost_usd(self._model, in_tok, out_tok),
        )
        return ProviderResponse(
            text="\n".join(text_parts).strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=latency_ms,
        )
