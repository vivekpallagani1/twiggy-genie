"""LLM provider abstractions for Genie agent orchestration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ToolDeclaration:
    name: str
    description: str
    parameters_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: bytes | None = None


@dataclass(frozen=True, slots=True)
class ProviderUsage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    text: str
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    usage: ProviderUsage = field(default_factory=lambda: ProviderUsage(model="unknown"))
    latency_ms: int = 0


class LLMProvider(Protocol):
    """Abstract async LLM provider supporting multi-turn tool calling."""

    async def generate(
        self,
        *,
        system_instruction: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDeclaration],
        timeout_seconds: int,
    ) -> ProviderResponse: ...
