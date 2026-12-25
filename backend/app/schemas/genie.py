"""Pydantic v2 schemas for Genie chat sessions, messages, streaming, and trusted approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class SessionSummaryOut(BaseModel):
    id: UUID
    title: str | None
    context: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ChatMessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    tool_calls: list[dict[str, Any]] | None = None
    tool_results: list[dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime


class SessionDetailOut(BaseModel):
    session: SessionSummaryOut
    messages: list[ChatMessageOut]


class AppContextIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_route: str | None = Field(default=None, max_length=200)
    restaurant_id: str | None = Field(default=None, max_length=20)
    dish_id: str | None = Field(default=None, max_length=20)
    order_id: str | None = Field(default=None, max_length=32)


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    preferred_language: str | None = Field(default=None, max_length=16)
    app_context: AppContextIn | None = None


class AgentEventOut(BaseModel):
    id: str
    event: str
    data: dict[str, Any]


class SendMessageResponse(BaseModel):
    session_id: UUID
    message_id: UUID
    reply: str
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    context: dict[str, Any]
    metadata: dict[str, Any]
    events: list[AgentEventOut]


class ApproveSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str | None = Field(default=None, min_length=8, max_length=64)


class SessionApprovalResponse(BaseModel):
    status: str
    confirmation_id: str
    requires_high_value_confirm: bool
    order: dict[str, Any] | None = None
