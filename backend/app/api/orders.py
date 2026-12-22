"""Order preview, trusted web approvals, placement, tracking, and cancellation REST endpoints."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Body, Depends, Header, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.core.config import get_settings
from app.db.session import get_db, get_session_factory
from app.models.order import Order, OrderEvent
from app.schemas.order import (
    ApprovalResponse,
    CancelOrderRequest,
    OrderOut,
    OrderPreviewRequest,
    OrderPreviewResponse,
    PlaceOrderRequest,
)
from app.services import order_service
from app.services.simulator_service import TERMINAL_STATUSES, advance_order_lifecycle

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse, status_code=status.HTTP_200_OK)
def preview_order_endpoint(
    payload: OrderPreviewRequest | None = Body(default=None),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> OrderPreviewResponse:
    return order_service.preview_order(
        session,
        principal.user,
        address_id=payload.address_id if payload is not None else None,
    )


@router.post(
    "/confirmations/{confirmation_id}/approve",
    response_model=ApprovalResponse,
    status_code=status.HTTP_200_OK,
)
def approve_order_first_step_endpoint(
    confirmation_id: str,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> ApprovalResponse:
    """Trusted first-party user approval endpoint (user:web only)."""
    return order_service.approve_order_first_step(
        session, principal.user, confirmation_id=confirmation_id
    )


@router.post(
    "/confirmations/{confirmation_id}/approve-high-value",
    response_model=ApprovalResponse,
    status_code=status.HTTP_200_OK,
)
def approve_order_high_value_endpoint(
    confirmation_id: str,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> ApprovalResponse:
    """Trusted second-step user approval endpoint for orders > INR 2,000 (user:web only)."""
    return order_service.approve_order_high_value(
        session, principal.user, confirmation_id=confirmation_id
    )


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order_endpoint(
    payload: PlaceOrderRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> OrderOut:
    return order_service.place_order(
        session,
        principal.user,
        confirmation_id=payload.confirmation_id,
        channel="web_trusted",
        idempotency_key=idempotency_key,
    )


@router.get("", response_model=list[OrderOut], status_code=status.HTTP_200_OK)
def list_orders_endpoint(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> list[OrderOut]:
    return order_service.list_orders(session, principal.user)


@router.get("/{order_id}", response_model=OrderOut, status_code=status.HTTP_200_OK)
def track_order_endpoint(
    order_id: str,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> OrderOut:
    return order_service.track_order(session, principal.user, order_id=order_id)


def _format_sse(event: str, data: dict, event_id: str | None = None) -> str:
    lines: list[str] = []
    if event_id:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {json.dumps(data, default=str)}")
    lines.append("")
    return "\n".join(lines) + "\n"


@router.get("/{order_id}/events")
async def stream_order_events_endpoint(
    order_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> StreamingResponse:
    """Authenticated SSE stream for live G3 order lifecycle events with Last-Event-ID replay."""
    initial_order = order_service.track_order(session, principal.user, order_id=order_id)
    user_id = principal.user.id
    settings = get_settings()
    session_factory = get_session_factory()

    async def event_generator() -> AsyncIterator[str]:
        seen_event_ids: set[str] = set()
        last_heartbeat = time.monotonic()

        # Emit initial authoritative snapshot
        yield _format_sse(
            "order_snapshot",
            {"order": initial_order.model_dump(mode="json")},
            event_id=f"snap-{initial_order.id}-{initial_order.status}",
        )

        # Replay missed events if Last-Event-ID was provided
        with session_factory() as db:
            events = list(
                db.scalars(
                    select(OrderEvent)
                    .where(OrderEvent.order_id == order_id)
                    .order_by(OrderEvent.created_at.asc(), OrderEvent.id.asc())
                ).all()
            )
            if last_event_id:
                seen_before_cursor = True
                for ev in events:
                    ev_id_str = str(ev.id)
                    if ev_id_str == last_event_id:
                        seen_before_cursor = False
                        seen_event_ids.add(ev_id_str)
                        continue
                    if seen_before_cursor and last_event_id in {str(e.id) for e in events}:
                        seen_event_ids.add(ev_id_str)
                        continue
                    seen_event_ids.add(ev_id_str)
                    yield _format_sse(
                        "order_status_changed",
                        {
                            "order_id": order_id,
                            "from_status": ev.from_status,
                            "to_status": ev.to_status,
                            "actor": ev.actor,
                            "note": ev.note,
                            "created_at": ev.created_at.isoformat(),
                        },
                        event_id=ev_id_str,
                    )
            else:
                for ev in events:
                    seen_event_ids.add(str(ev.id))

        if initial_order.status in TERMINAL_STATUSES:
            terminal_ev = "order_delivered" if initial_order.status == "DELIVERED" else "order_cancelled"
            yield _format_sse(
                terminal_ev,
                {"order_id": order_id, "status": initial_order.status},
                event_id=f"term-{order_id}-{initial_order.status}",
            )
            yield _format_sse("stream_complete", {"order_id": order_id, "status": initial_order.status})
            return

        while True:
            if await request.is_disconnected():
                break

            await asyncio.sleep(settings.order_sse_poll_seconds)
            if await request.is_disconnected():
                break

            with session_factory() as db:
                order_row = db.scalar(
                    select(Order)
                    .options(selectinload(Order.events))
                    .where(Order.id == order_id, Order.user_id == user_id)
                )
                if order_row is None:
                    yield _format_sse("error", {"code": "ORDER_NOT_FOUND", "message": "Order not found."})
                    break

                advance_order_lifecycle(db, order_id, settings=settings)
                db.commit()
                db.refresh(order_row)
                events = sorted(order_row.events, key=lambda e: (e.created_at, str(e.id)))
                current_status = order_row.status

            emitted_any = False
            for ev in events:
                ev_id_str = str(ev.id)
                if ev_id_str in seen_event_ids:
                    continue
                seen_event_ids.add(ev_id_str)
                emitted_any = True
                yield _format_sse(
                    "order_status_changed",
                    {
                        "order_id": order_id,
                        "from_status": ev.from_status,
                        "to_status": ev.to_status,
                        "actor": ev.actor,
                        "note": ev.note,
                        "created_at": ev.created_at.isoformat(),
                    },
                    event_id=ev_id_str,
                )

            if current_status in TERMINAL_STATUSES:
                terminal_ev = "order_delivered" if current_status == "DELIVERED" else "order_cancelled"
                yield _format_sse(
                    terminal_ev,
                    {"order_id": order_id, "status": current_status},
                    event_id=f"term-{order_id}-{current_status}",
                )
                yield _format_sse("stream_complete", {"order_id": order_id, "status": current_status})
                break

            if not emitted_any and (time.monotonic() - last_heartbeat) >= settings.order_sse_heartbeat_seconds:
                last_heartbeat = time.monotonic()
                yield _format_sse("heartbeat", {"order_id": order_id, "status": current_status})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{order_id}/cancel", response_model=OrderOut, status_code=status.HTTP_200_OK)
def cancel_order_endpoint(
    order_id: str,
    payload: CancelOrderRequest | None = Body(default=None),
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> OrderOut:
    return order_service.cancel_order(
        session,
        principal.user,
        order_id=order_id,
        reason=payload.reason if payload is not None else None,
    )
