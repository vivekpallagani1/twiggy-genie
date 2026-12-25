"""Bounded Genie AI agent orchestrator with live SSE streaming, MCP HTTP tools, and trusted approvals."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.context import merge_session_constraints
from app.agent.intent import extract_turn_intent
from app.agent.mcp_client import GenieMCPClient
from app.agent.prompts import build_system_instruction
from app.agent.providers.base import LLMProvider, ToolDeclaration
from app.agent.providers.deterministic_test import DeterministicTestProvider
from app.agent.providers.gemini import GeminiProvider
from app.agent.tool_policy import filter_authorized_tools, validate_and_harden_tool_call
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import create_access_token
from app.models.chat import ChatMessage, ChatSession
from app.models.order import Confirmation, Order
from app.models.user import User
from app.repositories.address_repo import AddressRepository
from app.services import cart_service, order_service, preference_service

_session_locks: dict[UUID, asyncio.Lock] = {}


def _get_session_lock(session_id: UUID) -> asyncio.Lock:
    lock = _session_locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _session_locks[session_id] = lock
    return lock


@dataclass(frozen=True, slots=True)
class AgentEvent:
    event: str
    data: dict[str, Any]
    id: str = field(default_factory=lambda: uuid4().hex[:12])


@dataclass(slots=True)
class AgentTurnResult:
    session_id: UUID
    message_id: UUID
    reply: str
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    context: dict[str, Any]
    metadata: dict[str, Any]
    events: list[AgentEvent]


def _load_owned_session(db: Session, user: User, session_id: UUID, *, for_update: bool = False) -> ChatSession:
    stmt = select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    chat_session = db.scalar(stmt)
    if chat_session is None:
        raise AppError(
            status_code=404,
            code="SESSION_NOT_FOUND",
            message="Genie conversation session not found.",
        )
    return chat_session


def create_session(db: Session, user: User, *, title: str | None = None) -> ChatSession:
    chat_session = ChatSession(
        user_id=user.id,
        title=(title.strip()[:200] if title and title.strip() else "New Genie Order"),
        context_json={"active_constraints": {}},
    )
    db.add(chat_session)
    db.commit()
    db.refresh(chat_session)
    return chat_session


def list_sessions(db: Session, user: User) -> list[ChatSession]:
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())
    )
    return list(db.scalars(stmt).all())


def get_session_detail(db: Session, user: User, session_id: UUID) -> tuple[ChatSession, list[ChatMessage]]:
    chat_session = _load_owned_session(db, user, session_id)
    msgs = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session.id)
            .order_by(ChatMessage.created_at.asc())
        ).all()
    )
    return chat_session, msgs


def reset_session_constraints(db: Session, user: User, session_id: UUID) -> ChatSession:
    chat_session = _load_owned_session(db, user, session_id, for_update=True)
    ctx = dict(chat_session.context_json or {})
    ctx["active_constraints"] = {}
    chat_session.context_json = ctx
    db.commit()
    db.refresh(chat_session)
    return chat_session


def delete_session(db: Session, user: User, session_id: UUID) -> None:
    chat_session = _load_owned_session(db, user, session_id, for_update=True)
    db.delete(chat_session)
    db.commit()


def _persist_turn_messages(
    db: Session,
    *,
    chat_session: ChatSession,
    user_text: str,
    assistant_text: str,
    tool_calls: list[dict[str, Any]],
    tool_results: list[dict[str, Any]],
    metadata: dict[str, Any],
    new_context: dict[str, Any],
) -> ChatMessage:
    db.add(ChatMessage(session_id=chat_session.id, role="user", content=user_text))
    assistant_msg = ChatMessage(
        session_id=chat_session.id,
        role="assistant",
        content=assistant_text,
        tool_calls_json=tool_calls or None,
        tool_results_json=tool_results or None,
        metadata_json=metadata,
    )
    db.add(assistant_msg)
    chat_session.context_json = new_context
    db.commit()
    db.refresh(assistant_msg)
    return assistant_msg


def _build_bounded_history(db: Session, session_id: UUID, limit: int = 6) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        ).all()
    )
    rows.reverse()
    return [{"role": r.role, "content": r.content} for r in rows]


def _compact_tool_result_for_llm(tool_name: str, result_dict: dict[str, Any]) -> dict[str, Any]:
    """Strip repetitive metadata fields before sending tool results back to the LLM."""
    if tool_name in ("search_restaurants", "search_dishes", "get_menu"):
        compact: dict[str, Any] = {
            "total": result_dict.get("total", 0),
            "limit": result_dict.get("limit"),
            "offset": result_dict.get("offset", 0),
            "has_more": result_dict.get("has_more", False),
            "next_offset": result_dict.get("next_offset"),
        }
        if "restaurant" in result_dict and isinstance(result_dict["restaurant"], dict):
            r = result_dict["restaurant"]
            compact["restaurant"] = {
                "id": r.get("id"),
                "name": r.get("name"),
                "cuisine": r.get("cuisine"),
                "is_open": r.get("is_open"),
                "rating": r.get("rating"),
            }
        items = result_dict.get("items") or []
        if tool_name == "search_restaurants":
            compact["items"] = [
                {
                    "id": i.get("id"),
                    "name": i.get("name"),
                    "cuisine": i.get("cuisine"),
                    "rating": i.get("rating"),
                    "is_open": i.get("is_open"),
                    "price_band": i.get("price_band"),
                    "eta_min": i.get("estimated_eta_minutes"),
                }
                for i in items
            ]
        else:
            compact["items"] = [
                {
                    "id": i.get("id"),
                    "restaurant_id": i.get("restaurant_id"),
                    "name": i.get("name"),
                    "veg_type": i.get("veg_type"),
                    "jain_friendly": i.get("jain_friendly"),
                    "spice_level": i.get("spice_level"),
                    "allergens": i.get("allergens"),
                    "price_rupees": i.get("price_rupees"),
                    "prep_minutes": i.get("prep_minutes"),
                    "rating": i.get("rating"),
                }
                for i in items
            ]
        return compact
    return result_dict


async def _execute_genie_turn(
    db: Session,
    *,
    user: User,
    session_id: UUID,
    message: str,
    emit: Callable[[AgentEvent], Awaitable[None]],
    preferred_language: str | None = None,
    app_context: dict[str, Any] | None = None,
    provider_factory: Callable[[Settings], LLMProvider] | None = None,
    mcp_client_factory: Callable[[str, Settings], Any] | None = None,
    settings: Settings | None = None,
) -> AgentTurnResult:
    cfg = settings or get_settings()
    lock = _get_session_lock(session_id)

    async with lock:
        turn_start = time.monotonic()
        correlation_id = uuid4().hex[:12]
        events: list[AgentEvent] = []

        async def _emit(event_name: str, data: dict[str, Any]) -> None:
            ev = AgentEvent(event=event_name, data=data)
            events.append(ev)
            await emit(ev)

        await _emit("message_start", {"session_id": str(session_id), "correlation_id": correlation_id})

        chat_session = _load_owned_session(db, user, session_id)
        ctx = dict(chat_session.context_json or {})
        active_cart = cart_service.view_cart(db, user)
        pending_conf_id = ctx.get("pending_confirmation_id")
        has_pending_conf = False
        if pending_conf_id:
            conf_row = db.get(Confirmation, pending_conf_id)
            has_pending_conf = conf_row is not None and conf_row.status == "PENDING"
            if not has_pending_conf:
                ctx.pop("pending_confirmation_id", None)
                ctx.pop("pending_cart_version", None)
                ctx.pop("pending_approval_state", None)

        cancellable_count = int(
            db.scalar(
                select(func.count())
                .select_from(Order)
                .where(Order.user_id == user.id, Order.status.in_(("PLACED", "ACCEPTED")))
            )
            or 0
        )

        extracted = extract_turn_intent(
            message,
            has_cart_or_selection=bool(active_cart.items or ctx.get("selected_dish_ids")),
            has_pending_confirmation=has_pending_conf,
            active_cancellable_order_count=cancellable_count,
        )
        ctx["last_instruction"] = message[:200]
        if preferred_language in ("en-IN", "hi-IN", "te-IN"):
            ctx["preferred_language"] = preferred_language
        if extracted.preferred_response_language:
            ctx["preferred_language"] = extracted.preferred_response_language
        effective_pref_lang = (
            extracted.preferred_response_language
            or preferred_language
            or ctx.get("preferred_language")
        )
        if app_context:
            safe_app_ctx: dict[str, str] = {}
            if isinstance(app_context.get("current_route"), str):
                safe_app_ctx["current_route"] = app_context["current_route"][:200]
            if isinstance(app_context.get("restaurant_id"), str) and app_context["restaurant_id"].strip():
                safe_app_ctx["restaurant_id"] = app_context["restaurant_id"].strip()[:20]
            if isinstance(app_context.get("dish_id"), str) and app_context["dish_id"].strip():
                safe_app_ctx["dish_id"] = app_context["dish_id"].strip()[:20]
            if isinstance(app_context.get("order_id"), str) and app_context["order_id"].strip():
                safe_app_ctx["order_id"] = app_context["order_id"].strip()[:32]
            if safe_app_ctx:
                ctx["app_context"] = safe_app_ctx
        ctx["current_cart_summary"] = {
            "restaurant_id": active_cart.restaurant_id,
            "total_rupees": active_cart.total_paise // 100,
            "items": [
                {
                    "dish_id": i.dish_id,
                    "dish_name": i.dish_name,
                    "quantity": i.quantity,
                    "unit_price_rupees": i.unit_price_paise // 100,
                }
                for i in active_cart.items
            ],
        }
        updated_constraints = merge_session_constraints(ctx.get("active_constraints"), extracted)
        ctx["active_constraints"] = updated_constraints

        # If a new constraint tightened beyond an existing preview, invalidate pending confirmation.
        if pending_conf_id and has_pending_conf and updated_constraints != (chat_session.context_json or {}).get("active_constraints"):
            conf_row = db.get(Confirmation, pending_conf_id)
            if conf_row is not None and conf_row.status == "PENDING":
                conf_row.status = "INVALIDATED"
                db.commit()
            ctx.pop("pending_confirmation_id", None)
            ctx.pop("pending_cart_version", None)
            ctx.pop("pending_approval_state", None)
            has_pending_conf = False

        # 1. Trusted conversational approval path (deterministic, never LLM-approved).
        if extracted.is_conversational_approval and pending_conf_id and has_pending_conf:
            approval_res = await _handle_trusted_conversational_approval(
                db, user=user, ctx=ctx, confirmation_id=str(pending_conf_id), emit=_emit
            )
            latency_ms = int((time.monotonic() - turn_start) * 1000)
            meta = {"mode": "trusted_approval", "latency_ms": latency_ms, "tool_call_count": 0}
            msg_row = _persist_turn_messages(
                db,
                chat_session=chat_session,
                user_text=message,
                assistant_text=approval_res,
                tool_calls=[],
                tool_results=[],
                metadata=meta,
                new_context=ctx,
            )
            await _emit("message_complete", {"message_id": str(msg_row.id), "reply": approval_res})
            return AgentTurnResult(
                session_id=session_id,
                message_id=msg_row.id,
                reply=approval_res,
                tool_calls=[],
                tool_results=[],
                context=ctx,
                metadata=meta,
                events=events,
            )

        # 2. Ambiguous / unknown-allergen clarification short-circuit.
        if extracted.clarification_needed:
            reply_text = extracted.clarification_needed
            ctx["pending_clarification"] = reply_text
            await _emit("clarification_required", {"question": reply_text})
            await _emit("text_delta", {"delta": reply_text})
            latency_ms = int((time.monotonic() - turn_start) * 1000)
            meta = {"mode": "clarification", "latency_ms": latency_ms, "tool_call_count": 0}
            msg_row = _persist_turn_messages(
                db,
                chat_session=chat_session,
                user_text=message,
                assistant_text=reply_text,
                tool_calls=[],
                tool_results=[],
                metadata=meta,
                new_context=ctx,
            )
            await _emit("message_complete", {"message_id": str(msg_row.id), "reply": reply_text})
            return AgentTurnResult(
                session_id=session_id,
                message_id=msg_row.id,
                reply=reply_text,
                tool_calls=[],
                tool_results=[],
                context=ctx,
                metadata=meta,
                events=events,
            )

        if (
            extracted.navigation_target
            and extracted.primary_intent == "navigate"
            and not extracted.requires_tool_answer
            and extracted.navigation_target
            not in ("cart", "preferences", "orders", "order_tracking", "restaurant_menu")
        ):
            is_scroll = extracted.navigation_target.startswith("scroll_")
            nav_msg = {
                "genie": "Opening Genie Chat.",
                "chat_history": "Opening your Genie chat history.",
                "profile": "Opening your profile and dietary settings.",
                "addresses": "Opening your delivery addresses.",
                "restaurants": "Opening the restaurant catalogue.",
                "home": "Opening the home page.",
                "back": "Going back to the previous page.",
                "forward": "Going forward to the next page.",
                "scroll_down": "Scrolling down.",
                "scroll_up": "Scrolling up.",
                "scroll_top": "Scrolling to the top of the page.",
                "scroll_bottom": "Scrolling to the bottom of the page.",
            }.get(extracted.navigation_target, f"Opening {extracted.navigation_target}.")
            action_payload = {
                "type": "scroll" if is_scroll else "navigate",
                "target": extracted.navigation_target,
                "route": extracted.navigation_route,
            }
            await _emit("ui_action", action_payload)
            await _emit("text_delta", {"delta": nav_msg})
            meta = {
                "model": None,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "is_estimated_cost": True,
                "tool_call_count": 0,
                "llm_call_count": 0,
                "latency_ms": int((time.monotonic() - turn_start) * 1000),
                "ui_action": action_payload,
            }
            msg_row = _persist_turn_messages(
                db,
                chat_session=chat_session,
                user_text=message,
                assistant_text=nav_msg,
                tool_calls=[],
                tool_results=[],
                metadata=meta,
                new_context=ctx,
            )
            await _emit("message_complete", {"message_id": str(msg_row.id), "reply": nav_msg, "metadata": meta})
            return AgentTurnResult(
                session_id=session_id,
                message_id=msg_row.id,
                reply=nav_msg,
                tool_calls=[],
                tool_results=[],
                context=ctx,
                metadata=meta,
                events=events,
            )

        # 3. Provider initialization (fails cleanly with 503 if GEMINI_API_KEY missing).
        if provider_factory is not None:
            provider = provider_factory(cfg)
        elif cfg.llm_provider == "deterministic_test" and cfg.environment in ("development", "test"):
            provider = DeterministicTestProvider()
        else:
            provider = GeminiProvider(settings=cfg)

        # 4. Mint short-lived server-controlled agent:internal token for /mcp.
        destructive_ops: list[str] = []
        if extracted.explicit_cancel_order:
            destructive_ops.append("cancel_order")
        if extracted.explicit_clear_cart:
            destructive_ops.append("clear_cart")
        allowed_dops = tuple(destructive_ops)

        internal_token = create_access_token(
            user_id=user.id,
            scope="agent:internal",
            settings=cfg,
            allowed_destructive_ops=allowed_dops,
        )
        mcp_client = (
            mcp_client_factory(internal_token, cfg)
            if mcp_client_factory is not None
            else GenieMCPClient(internal_token=internal_token, settings=cfg)
        )

        discovered_tools: list[ToolDeclaration] = await mcp_client.list_tools()
        authorized_tools = filter_authorized_tools(
            discovered_tools, allowed_destructive_ops=allowed_dops
        )
        authorized_names = {t.name for t in authorized_tools}

        addr = AddressRepository(db).get_default_active_for_user(user.id)
        pref_signals = preference_service.get_active_ranking_signals(db, user.id)
        preference_note = preference_service.build_prompt_preference_note(pref_signals)
        system_instruction = build_system_instruction(
            user=user,
            city=addr.city if addr else user.city,
            active_constraints=updated_constraints,
            context=ctx,
            preference_note=preference_note,
            detected_language=extracted.detected_language,
            preferred_language=effective_pref_lang,
            primary_intent=extracted.primary_intent,
            negated_order_placement=extracted.negated_order_placement,
        )
        nav_emitted_this_turn = False
        if extracted.navigation_target:
            nav_route = extracted.navigation_route
            if extracted.navigation_target == "restaurant_menu":
                rest_id = (ctx.get("app_context") or {}).get("restaurant_id") or ctx.get("selected_restaurant_id")
                if not rest_id and extracted.restaurant_ordinal is not None:
                    rec_rests = ctx.get("recommended_restaurants") or []
                    if 0 <= extracted.restaurant_ordinal < len(rec_rests):
                        rest_id = rec_rests[extracted.restaurant_ordinal].get("id")
                    else:
                        from app.services import catalogue_service

                        page_rests = catalogue_service.search_restaurants(
                            db,
                            city=(addr.city if addr else user.city),
                            is_open=True,
                            limit=5,
                        )
                        if 0 <= extracted.restaurant_ordinal < len(page_rests.items):
                            rest_id = page_rests.items[extracted.restaurant_ordinal].id
                if rest_id:
                    nav_route = f"/restaurants/{rest_id}"
            elif extracted.navigation_target == "order_tracking":
                ord_id = (ctx.get("app_context") or {}).get("order_id") or ctx.get("last_order_id")
                if not ord_id:
                    user_orders = order_service.list_orders(db, user)
                    if user_orders:
                        ord_id = user_orders[0].id
                if ord_id:
                    nav_route = f"/orders/{ord_id}"
                    ctx["last_order_id"] = ord_id
            await _emit(
                "ui_action",
                {
                    "type": "scroll" if extracted.navigation_target.startswith("scroll_") else "navigate",
                    "target": extracted.navigation_target,
                    "route": nav_route,
                },
            )
            nav_emitted_this_turn = True
        history = _build_bounded_history(db, session_id)
        messages: list[dict[str, Any]] = [*history, {"role": "user", "content": message}]

        recorded_calls: list[dict[str, Any]] = []
        recorded_results: list[dict[str, Any]] = []
        total_in_tok = 0
        total_out_tok = 0
        total_tok = 0
        total_cost: float | None = 0.0
        provider_latency_ms = 0
        tool_latency_ms = 0
        llm_calls = 0
        model_name = cfg.gemini_model
        final_text = ""

        for _iteration in range(cfg.agent_max_iterations):
            resp = await provider.generate(
                system_instruction=system_instruction,
                messages=messages,
                tools=authorized_tools,
                timeout_seconds=cfg.agent_request_timeout_seconds,
            )
            llm_calls += 1
            provider_latency_ms += resp.latency_ms
            model_name = resp.usage.model
            total_in_tok += resp.usage.input_tokens
            total_out_tok += resp.usage.output_tokens
            total_tok += resp.usage.total_tokens
            if resp.usage.estimated_cost_usd is None:
                total_cost = None
            elif total_cost is not None:
                total_cost = round(total_cost + resp.usage.estimated_cost_usd, 8)

            if not resp.tool_calls:
                final_text = resp.text or "Here is what I found."
                break

            if len(recorded_calls) + len(resp.tool_calls) > cfg.agent_max_tool_calls:
                final_text = (
                    resp.text
                    or "I reached the maximum number of steps for this turn. Please clarify or confirm how you'd like to proceed."
                )
                break

            messages.append(
                {
                    "role": "assistant_tool_calls",
                    "text": resp.text,
                    "tool_calls": [
                        {
                            "name": tc.name,
                            "arguments": tc.arguments,
                            "thought_signature": tc.thought_signature,
                        }
                        for tc in resp.tool_calls
                    ],
                }
            )

            turn_tool_results: list[dict[str, Any]] = []
            for tc in resp.tool_calls:
                await _emit("tool_start", {"tool_call_id": tc.id, "tool": tc.name})
                try:
                    hardened_args = validate_and_harden_tool_call(
                        tc.name,
                        tc.arguments,
                        authorized_tool_names=authorized_names,
                        active_constraints=updated_constraints,
                        bound_cancel_order_id=extracted.cancel_order_id,
                    )
                    result_dict, is_err, t_ms = await mcp_client.call_tool(tc.name, hardened_args)
                    tool_latency_ms += t_ms
                except AppError as exc:
                    result_dict = {"error": {"code": exc.code, "message": exc.message}}
                    is_err = True
                    t_ms = 0

                recorded_calls.append({"id": tc.id, "name": tc.name, "arguments": tc.arguments})
                recorded_results.append(
                    {"id": tc.id, "name": tc.name, "is_error": is_err, "result": result_dict}
                )
                compact_for_llm = (
                    result_dict if is_err else _compact_tool_result_for_llm(tc.name, result_dict)
                )
                turn_tool_results.append({"name": tc.name, "result": compact_for_llm})

                if is_err:
                    await _emit(
                        "tool_error",
                        {"tool_call_id": tc.id, "tool": tc.name, "error": result_dict},
                    )
                else:
                    await _emit(
                        "tool_end",
                        {"tool_call_id": tc.id, "tool": tc.name, "latency_ms": t_ms},
                    )
                    await _update_context_and_emit_domain_events(
                        tool_name=tc.name,
                        result_dict=result_dict,
                        ctx=ctx,
                        emit=_emit,
                    )
                    if not nav_emitted_this_turn:
                        if tc.name == "get_menu" and isinstance(result_dict.get("restaurant"), dict):
                            rid = result_dict["restaurant"].get("id")
                            if rid:
                                await _emit(
                                    "ui_action",
                                    {
                                        "type": "navigate",
                                        "target": "restaurant_menu",
                                        "route": f"/restaurants/{rid}",
                                    },
                                )
                                nav_emitted_this_turn = True
                        elif (
                            tc.name in ("search_dishes", "search_restaurants")
                            and (result_dict.get("items") or [])
                            and extracted.primary_intent != "modify_quantity"
                        ):
                            q_param = tc.arguments.get("dish_name") or tc.arguments.get("restaurant_name") or ""
                            c_param = tc.arguments.get("cuisine") or ""
                            from urllib.parse import urlencode

                            qs = urlencode(
                                {k: v for k, v in (("q", q_param), ("cuisine", c_param)) if v}
                            )
                            await _emit(
                                "ui_action",
                                {
                                    "type": "navigate",
                                    "target": "restaurants",
                                    "route": f"/restaurants?{qs}" if qs else "/restaurants",
                                },
                            )
                            nav_emitted_this_turn = True

            messages.append({"role": "tool_results", "results": turn_tool_results})
        else:
            final_text = (
                "I couldn't find a dish matching all of your active constraints within the step limit. "
                "Would you like to relax a non-safety constraint like your budget, delivery time, or spice level?"
            )

        await _emit("text_delta", {"delta": final_text})

        total_latency_ms = int((time.monotonic() - turn_start) * 1000)
        metadata = {
            "model": model_name,
            "input_tokens": total_in_tok,
            "output_tokens": total_out_tok,
            "total_tokens": total_tok,
            "estimated_cost_usd": total_cost,
            "is_estimated_cost": True,
            "tool_call_count": len(recorded_calls),
            "llm_call_count": llm_calls,
            "latency_ms": total_latency_ms,
            "provider_latency_ms": provider_latency_ms,
            "tool_latency_ms": tool_latency_ms,
        }
        msg_row = _persist_turn_messages(
            db,
            chat_session=chat_session,
            user_text=message,
            assistant_text=final_text,
            tool_calls=recorded_calls,
            tool_results=recorded_results,
            metadata=metadata,
            new_context=ctx,
        )
        await _emit(
            "message_complete",
            {"message_id": str(msg_row.id), "reply": final_text, "metadata": metadata},
        )
        return AgentTurnResult(
            session_id=session_id,
            message_id=msg_row.id,
            reply=final_text,
            tool_calls=recorded_calls,
            tool_results=recorded_results,
            context=ctx,
            metadata=metadata,
            events=events,
        )


async def run_genie_turn(
    db: Session,
    *,
    user: User,
    session_id: UUID,
    message: str,
    preferred_language: str | None = None,
    app_context: dict[str, Any] | None = None,
    provider_factory: Callable[[Settings], LLMProvider] | None = None,
    mcp_client_factory: Callable[[str, Settings], Any] | None = None,
    settings: Settings | None = None,
) -> AgentTurnResult:
    """Execute one bounded Genie conversation turn and return the complete result."""

    async def _noop(_ev: AgentEvent) -> None:
        return None

    return await _execute_genie_turn(
        db,
        user=user,
        session_id=session_id,
        message=message,
        emit=_noop,
        preferred_language=preferred_language,
        app_context=app_context,
        provider_factory=provider_factory,
        mcp_client_factory=mcp_client_factory,
        settings=settings,
    )


async def stream_genie_turn(
    db: Session,
    *,
    user: User,
    session_id: UUID,
    message: str,
    preferred_language: str | None = None,
    app_context: dict[str, Any] | None = None,
    provider_factory: Callable[[Settings], LLMProvider] | None = None,
    mcp_client_factory: Callable[[str, Settings], Any] | None = None,
    settings: Settings | None = None,
) -> AsyncIterator[AgentEvent]:
    """Stream AgentEvent items incrementally in real time as each step executes."""
    queue: asyncio.Queue[AgentEvent | BaseException | None] = asyncio.Queue()

    async def _enqueue(ev: AgentEvent) -> None:
        await queue.put(ev)

    async def _runner() -> None:
        try:
            await _execute_genie_turn(
                db,
                user=user,
                session_id=session_id,
                message=message,
                emit=_enqueue,
                preferred_language=preferred_language,
                app_context=app_context,
                provider_factory=provider_factory,
                mcp_client_factory=mcp_client_factory,
                settings=settings,
            )
        except BaseException as exc:
            await queue.put(exc)
        finally:
            await queue.put(None)

    task = asyncio.create_task(_runner())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        if not task.done():
            task.cancel()


async def _update_context_and_emit_domain_events(
    *,
    tool_name: str,
    result_dict: dict[str, Any],
    ctx: dict[str, Any],
    emit: Callable[[str, dict[str, Any]], Awaitable[None]],
) -> None:
    if tool_name == "search_restaurants":
        r_items = result_dict.get("items") or []
        if r_items:
            ctx["recommended_restaurants"] = [
                {"id": r.get("id"), "name": r.get("name"), "cuisine": r.get("cuisine")}
                for r in r_items[:6]
                if r.get("id")
            ]

    if tool_name in ("search_dishes", "get_menu"):
        items = result_dict.get("items") or []
        if items:
            ctx["recommended_dishes"] = [
                {
                    "id": i.get("id"),
                    "name": i.get("name"),
                    "restaurant_id": i.get("restaurant_id"),
                    "price_rupees": i.get("price_rupees"),
                    "spice_level": i.get("spice_level"),
                }
                for i in items[:6]
                if i.get("id")
            ]

    if tool_name in ("add_to_cart", "update_cart", "remove_from_cart", "clear_cart"):
        ctx["cart_id"] = result_dict.get("id")
        ctx["cart_version"] = result_dict.get("version")
        ctx["selected_restaurant_id"] = result_dict.get("restaurant_id")
        items = result_dict.get("items") or []
        ctx["selected_dish_ids"] = [i.get("dish_id") for i in items if i.get("dish_id")]
        if items:
            last_item = items[-1]
            ctx["last_selected_item"] = {
                "dish_id": last_item.get("dish_id"),
                "dish_name": last_item.get("dish_name"),
                "quantity": last_item.get("quantity"),
                "unit_price_rupees": (last_item.get("unit_price_paise") or 0) // 100,
            }
        else:
            ctx.pop("last_selected_item", None)
        ctx.pop("pending_confirmation_id", None)
        ctx.pop("pending_cart_version", None)
        ctx.pop("pending_approval_state", None)
        await emit("cart_updated", {"cart": result_dict})

    elif tool_name == "preview_order":
        conf_id = result_dict.get("confirmation_id")
        requires_hv = bool(result_dict.get("requires_high_value_confirm"))
        ctx["pending_confirmation_id"] = conf_id
        ctx["pending_cart_version"] = ctx.get("cart_version")
        ctx["pending_high_value_confirm"] = requires_hv
        ctx["pending_approval_state"] = "AWAITING_FIRST_APPROVAL"
        await emit("order_preview", {"preview": result_dict})
        await emit(
            "confirmation_required",
            {
                "confirmation_id": conf_id,
                "requires_high_value_confirm": requires_hv,
                "total_paise": result_dict.get("total_paise"),
            },
        )


async def _handle_trusted_conversational_approval(
    db: Session,
    *,
    user: User,
    ctx: dict[str, Any],
    confirmation_id: str,
    emit: Callable[[str, dict[str, Any]], Awaitable[None]],
) -> str:
    """Trusted server-side approval handler (outside LLM loop)."""
    state = ctx.get("pending_approval_state")
    if state == "AWAITING_HIGH_VALUE_APPROVAL":
        order_service.approve_order_high_value(db, user, confirmation_id=confirmation_id)
        order = order_service.place_order(
            db, user, confirmation_id=confirmation_id, channel="web_trusted"
        )
        ctx.pop("pending_confirmation_id", None)
        ctx.pop("pending_cart_version", None)
        ctx.pop("pending_approval_state", None)
        ctx["last_order_id"] = order.id
        await emit("order_placed", {"order": order.model_dump(mode="json")})
        return f"High-value order {order.id} placed for ₹{order.total_rupees}!"

    app1 = order_service.approve_order_first_step(db, user, confirmation_id=confirmation_id)
    if not app1.ready_to_place:
        ctx["pending_approval_state"] = "AWAITING_HIGH_VALUE_APPROVAL"
        await emit("high_value_confirmation_required", {"confirmation_id": confirmation_id})
        return (
            "Your order exceeds ₹2,000. Please confirm a second time to authorize this high-value order."
        )

    order = order_service.place_order(
        db, user, confirmation_id=confirmation_id, channel="web_trusted"
    )
    ctx.pop("pending_confirmation_id", None)
    ctx.pop("pending_cart_version", None)
    ctx.pop("pending_approval_state", None)
    ctx["last_order_id"] = order.id
    await emit("order_placed", {"order": order.model_dump(mode="json")})
    return f"Order {order.id} placed! Total: ₹{order.total_rupees}. Estimated delivery: {order.eta_minutes} minutes."


def approve_session_order(
    db: Session,
    *,
    user: User,
    session_id: UUID,
    expected_confirmation_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Trusted user:web first-step approval endpoint bound to exact confirmation snapshot."""
    chat_session = _load_owned_session(db, user, session_id, for_update=True)
    ctx = dict(chat_session.context_json or {})
    conf_id = ctx.get("pending_confirmation_id")
    if not conf_id:
        raise AppError(
            status_code=409,
            code="CONFIRMATION_REQUIRED",
            message="No pending order preview confirmation in this session.",
        )
    if expected_confirmation_id is not None and expected_confirmation_id != conf_id:
        raise AppError(
            status_code=409,
            code="STALE_CONFIRMATION",
            message="Approval does not match the current pending confirmation snapshot.",
        )

    app1 = order_service.approve_order_first_step(db, user, confirmation_id=str(conf_id))
    if not app1.ready_to_place:
        ctx["pending_approval_state"] = "AWAITING_HIGH_VALUE_APPROVAL"
        chat_session.context_json = ctx
        db.commit()
        return {
            "status": "AWAITING_HIGH_VALUE_APPROVAL",
            "confirmation_id": conf_id,
            "requires_high_value_confirm": True,
            "order": None,
        }

    order = order_service.place_order(
        db,
        user,
        confirmation_id=str(conf_id),
        channel="web_trusted",
        idempotency_key=idempotency_key,
    )
    ctx.pop("pending_confirmation_id", None)
    ctx.pop("pending_cart_version", None)
    ctx.pop("pending_approval_state", None)
    ctx["last_order_id"] = order.id
    chat_session.context_json = ctx
    db.commit()
    return {
        "status": "ORDER_PLACED",
        "confirmation_id": conf_id,
        "requires_high_value_confirm": False,
        "order": order.model_dump(mode="json"),
    }


def approve_session_high_value(
    db: Session,
    *,
    user: User,
    session_id: UUID,
    expected_confirmation_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Trusted user:web second-step high-value (> INR 2,000) approval endpoint."""
    chat_session = _load_owned_session(db, user, session_id, for_update=True)
    ctx = dict(chat_session.context_json or {})
    conf_id = ctx.get("pending_confirmation_id")
    if not conf_id:
        raise AppError(
            status_code=409,
            code="CONFIRMATION_REQUIRED",
            message="No pending order preview confirmation in this session.",
        )
    if expected_confirmation_id is not None and expected_confirmation_id != conf_id:
        raise AppError(
            status_code=409,
            code="STALE_CONFIRMATION",
            message="High-value approval does not match the current pending confirmation snapshot.",
        )

    order_service.approve_order_high_value(db, user, confirmation_id=str(conf_id))
    order = order_service.place_order(
        db,
        user,
        confirmation_id=str(conf_id),
        channel="web_trusted",
        idempotency_key=idempotency_key,
    )
    ctx.pop("pending_confirmation_id", None)
    ctx.pop("pending_cart_version", None)
    ctx.pop("pending_approval_state", None)
    ctx["last_order_id"] = order.id
    chat_session.context_json = ctx
    db.commit()
    return {
        "status": "ORDER_PLACED",
        "confirmation_id": conf_id,
        "requires_high_value_confirm": True,
        "order": order.model_dump(mode="json"),
    }
