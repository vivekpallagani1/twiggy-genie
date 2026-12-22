"""Internal HTTP Streamable MCP client used by the Genie orchestrator."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.providers.base import ToolDeclaration
from app.core.config import Settings, get_settings


class GenieMCPClient:
    """Connects to the trusted /mcp endpoint over HTTP using an agent:internal JWT."""

    def __init__(self, *, internal_token: str, base_url: str | None = None, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self._mcp_url = f"{(base_url or cfg.agent_mcp_base_url).rstrip('/')}/mcp"
        self._token = internal_token
        self._timeout = float(cfg.agent_request_timeout_seconds)

    async def list_tools(self) -> list[ToolDeclaration]:
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=self._timeout,
        ) as http_client:
            async with streamable_http_client(self._mcp_url, http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    res = await session.list_tools()
                    return [
                        ToolDeclaration(
                            name=t.name,
                            description=t.description or "",
                            parameters_schema=dict(t.input_schema or {}),
                        )
                        for t in res.tools
                    ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], bool, int]:
        start = time.monotonic()
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self._token}"},
            timeout=self._timeout,
        ) as http_client:
            async with streamable_http_client(self._mcp_url, http_client=http_client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(name, arguments)
                    latency_ms = int((time.monotonic() - start) * 1000)
                    raw_text = result.content[0].text if result.content else "{}"
                    try:
                        parsed = json.loads(raw_text)
                    except json.JSONDecodeError:
                        parsed = {"raw_text": raw_text}
                    return parsed, bool(result.is_error), latency_ms
