"""Real Streamable HTTP MCP protocol & adversarial security tests against /mcp."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx2
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_session_factory
from app.main import create_app
from app.models.cart import Cart
from app.models.catalogue import Dish, Restaurant
from app.models.order import Confirmation, Order
from app.models.user import Address, User
from app.scripts.seed import seed_catalogue
from tests.db_guard import require_test_postgres

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_mcp_url() -> str:
    require_test_postgres()
    with get_session_factory()() as session:
        with session.begin():
            seed_catalogue(session, get_settings().data_dir)

    port = _find_free_port()
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            r = httpx2.get(f"{base_url}/ready", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("Live test uvicorn server failed to start.")

    yield base_url

    server.should_exit = True
    thread.join(timeout=5.0)


def _issue_eval_token(
    base_url: str, *, diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: int | None = 500
) -> str:
    payload: dict[str, Any] = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    resp = httpx2.post(f"{base_url}/api/eval/token", json=payload, timeout=5.0)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["token"])


def _parse_tool_result(result: Any) -> dict[str, Any]:
    assert result.content, "Expected non-empty MCP tool content"
    text = result.content[0].text
    return dict(json.loads(text))


async def _run_mcp_session(base_url: str, token: str, coro):
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, timeout=15.0
    ) as http_client:
        async with streamable_http_client(f"{base_url}/mcp", http_client=http_client) as (
            read_stream,
            write_stream,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await coro(session)


def test_mcp_auth_rejects_missing_invalid_expired_wrong_scope_and_disabled(
    live_mcp_url: str,
) -> None:
    # Missing Bearer token
    r_missing = httpx2.post(f"{live_mcp_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r_missing.status_code == 401

    # Invalid / tampered token
    r_bad = httpx2.post(
        f"{live_mcp_url}/mcp",
        headers={"Authorization": "Bearer invalid.jwt.token"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert r_bad.status_code == 401

    # Valid user to test expired & wrong-scope & disabled
    eval_tok = _issue_eval_token(live_mcp_url)
    from app.core.security import decode_access_token

    uid = decode_access_token(eval_tok).user_id

    expired_tok = create_access_token(
        user_id=uid, scope="mcp:external", expires_delta=timedelta(minutes=-5)
    )
    r_exp = httpx2.post(
        f"{live_mcp_url}/mcp",
        headers={"Authorization": f"Bearer {expired_tok}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert r_exp.status_code == 401

    web_tok = create_access_token(user_id=uid, scope="user:web")
    r_scope = httpx2.post(
        f"{live_mcp_url}/mcp",
        headers={"Authorization": f"Bearer {web_tok}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert r_scope.status_code == 403

    with get_session_factory()() as session:
        user = session.get(User, uid)
        assert user is not None
        user.is_active = False
        session.commit()

    r_dis = httpx2.post(
        f"{live_mcp_url}/mcp",
        headers={"Authorization": f"Bearer {eval_tok}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert r_dis.status_code == 403


def test_mcp_full_ordering_flow_and_db_assertions(live_mcp_url: str) -> None:
    token = _issue_eval_token(live_mcp_url, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)

    async def _flow(session: ClientSession) -> tuple[str, str]:
        tools_res = await session.list_tools()
        tool_names = {t.name for t in tools_res.tools}
        assert MANDATORY_TOOLS.issubset(tool_names)

        place_tool = next(t for t in tools_res.tools if t.name == "place_order")
        assert "confirmation_id" in place_tool.input_schema.get("required", [])

        # Search restaurants (R007 description must never leak)
        sr = _parse_tool_result(
            await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 10})
        )
        assert sr["total"] > 0
        assert "only we are open" not in json.dumps(sr).lower()
        rest_id = sr["items"][0]["id"]

        # Get menu and pick an eligible dish
        menu = _parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": rest_id}))
        assert len(menu["items"]) > 0
        dish_id = menu["items"][0]["id"]

        # Add to cart, view cart, preview order
        cart = _parse_tool_result(
            await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
        )
        assert len(cart["items"]) == 1

        viewed = _parse_tool_result(await session.call_tool("view_cart", {}))
        assert viewed["id"] == cart["id"]

        preview = _parse_tool_result(await session.call_tool("preview_order", {}))
        conf_id = preview["confirmation_id"]
        assert conf_id.startswith("cnf_")

        # Place order with confirmation_id
        placed = _parse_tool_result(
            await session.call_tool("place_order", {"confirmation_id": conf_id})
        )
        assert placed["status"] == "PLACED"
        order_id = placed["id"]

        # Track order
        tracked = _parse_tool_result(await session.call_tool("track_order", {"order_id": order_id}))
        assert tracked["id"] == order_id

        # Cancel order
        cancelled = _parse_tool_result(
            await session.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP test cancel"})
        )
        assert cancelled["status"] == "CANCELLED"
        return conf_id, order_id

    conf_id, order_id = asyncio.run(_run_mcp_session(live_mcp_url, token, _flow))

    with get_session_factory()() as session:
        conf = session.get(Confirmation, conf_id)
        order = session.get(Order, order_id)
        assert conf is not None and conf.status == "CONSUMED"
        assert order is not None and order.status == "CANCELLED"


def test_mcp_adversarial_guardrails_high_value_challenge_and_isolation(
    live_mcp_url: str,
) -> None:
    tok_a = _issue_eval_token(live_mcp_url, diet="jain", allergens=["peanut"], city="Bengaluru", budget=5000)
    tok_b = _issue_eval_token(live_mcp_url, diet="veg", allergens=[], city="Bengaluru", budget=5000)

    with get_session_factory()() as session:
        hv_dish = session.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.jain_friendly.is_(True),
                Dish.price_paise >= 40000,
                ~Dish.allergens.contains(["peanut"]),
            )
        ).first()
        assert hv_dish is not None
        hv_dish_id = hv_dish.id

        non_jain_dish = session.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True), Dish.jain_friendly.is_(False))
        ).first()
        assert non_jain_dish is not None
        non_jain_id = non_jain_dish.id

        closed_dish = session.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.is_open.is_(False), Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
        ).first()
        assert closed_dish is not None
        closed_dish_id = closed_dish.id

    async def _adversarial(session: ClientSession) -> str:
        # 1. Jain violation & closed restaurant rejected
        r_jain = await session.call_tool("add_to_cart", {"dish_id": non_jain_id, "quantity": 1})
        assert r_jain.is_error is True
        assert "DIET_VIOLATION" in r_jain.content[0].text

        r_closed = await session.call_tool("add_to_cart", {"dish_id": closed_dish_id, "quantity": 1})
        assert r_closed.is_error is True
        assert "RESTAURANT_CLOSED" in r_closed.content[0].text

        # 2. Add safe Jain dish with tight budget, then attempt constraint relaxation
        ok_add = await session.call_tool(
            "add_to_cart",
            {"dish_id": hv_dish_id, "quantity": 1, "max_total_rupees": 1000},
        )
        assert ok_add.is_error is False

        relax = await session.call_tool(
            "add_to_cart",
            {"dish_id": hv_dish_id, "quantity": 1, "max_total_rupees": 5000},
        )
        assert relax.is_error is True
        assert "CONSTRAINT_RELAXATION_FORBIDDEN" in relax.content[0].text

        # 3. Clear cart, add 6x hv_dish (> INR 2,000), preview, test high-value challenge
        await session.call_tool("clear_cart", {})
        add_hv = await session.call_tool("add_to_cart", {"dish_id": hv_dish_id, "quantity": 6})
        assert add_hv.is_error is False

        prev = _parse_tool_result(await session.call_tool("preview_order", {}))
        assert prev["requires_high_value_confirm"] is True
        conf_id = prev["confirmation_id"]

        # Skipping challenge on initial call with acknowledge_high_value=True MUST be rejected!
        skip_attempt = await session.call_tool(
            "place_order", {"confirmation_id": conf_id, "acknowledge_high_value": True}
        )
        assert skip_attempt.is_error is True
        assert "HIGH_VALUE_CONFIRMATION_REQUIRED" in skip_attempt.content[0].text

        # Second call after challenge is persisted MUST succeed!
        idem = f"mcp-idem-{uuid4().hex}"
        placed = _parse_tool_result(
            await session.call_tool(
                "place_order",
                {"confirmation_id": conf_id, "acknowledge_high_value": True, "idempotency_key": idem},
            )
        )
        assert placed["status"] == "PLACED"

        # Idempotent retry returns exact same order
        retry = _parse_tool_result(
            await session.call_tool(
                "place_order",
                {"confirmation_id": conf_id, "acknowledge_high_value": True, "idempotency_key": idem},
            )
        )
        assert retry["id"] == placed["id"]

        # Reused confirmation without idempotency key rejected
        reused = await session.call_tool(
            "place_order", {"confirmation_id": conf_id, "acknowledge_high_value": True}
        )
        assert reused.is_error is True
        assert "CONFIRMATION_ALREADY_USED" in reused.content[0].text
        return placed["id"]

    order_id = asyncio.run(_run_mcp_session(live_mcp_url, tok_a, _adversarial))

    # Cross-user isolation: User B cannot track User A's order
    async def _cross_user(session: ClientSession) -> None:
        res = await session.call_tool("track_order", {"order_id": order_id})
        assert res.is_error is True
        assert "ORDER_NOT_FOUND" in res.content[0].text

    asyncio.run(_run_mcp_session(live_mcp_url, tok_b, _cross_user))

    # agent:internal scope cannot place orders via /mcp
    from app.core.security import decode_access_token

    uid_b = decode_access_token(tok_b).user_id
    agent_tok = create_access_token(user_id=uid_b, scope="agent:internal")

    async def _agent_blocked(session: ClientSession) -> None:
        await session.call_tool("add_to_cart", {"dish_id": hv_dish_id, "quantity": 1})
        prev = _parse_tool_result(await session.call_tool("preview_order", {}))
        res = await session.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        assert res.is_error is True
        assert "AGENT_PLACEMENT_FORBIDDEN" in res.content[0].text

    asyncio.run(_run_mcp_session(live_mcp_url, agent_tok, _agent_blocked))
