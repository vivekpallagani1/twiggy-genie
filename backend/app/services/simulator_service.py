"""Restart-safe, duplicate-proof order lifecycle simulator backed by PostgreSQL timestamps."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.order import Order, OrderEvent

LIFECYCLE_SEQUENCE: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})


def advance_order_lifecycle(
    session: Session,
    order_id: str,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> Order | None:
    """Advance an order sequentially based on persisted placed_at and stage interval.

    Uses SELECT ... FOR UPDATE and INSERT ... ON CONFLICT (order_id, to_status) DO NOTHING
    so restarts, sleep/wake cycles, or concurrent workers never skip, reverse, or duplicate events.
    """
    cfg = settings or get_settings()
    current_time = now or datetime.now(UTC)

    order = session.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        return None
    if order.status in TERMINAL_STATUSES:
        return order

    try:
        current_idx = LIFECYCLE_SEQUENCE.index(order.status)
    except ValueError:
        return order

    elapsed_seconds = max(0.0, (current_time - order.placed_at).total_seconds())
    interval = max(1, cfg.order_stage_interval_seconds)
    target_idx = min(len(LIFECYCLE_SEQUENCE) - 1, int(elapsed_seconds // interval))

    if target_idx <= current_idx:
        return order

    for next_idx in range(current_idx + 1, target_idx + 1):
        prev_status = LIFECYCLE_SEQUENCE[next_idx - 1]
        next_status = LIFECYCLE_SEQUENCE[next_idx]
        event_time = order.placed_at + timedelta(seconds=next_idx * interval)
        if event_time > current_time:
            event_time = current_time

        stmt = (
            pg_insert(OrderEvent)
            .values(
                order_id=order.id,
                from_status=prev_status,
                to_status=next_status,
                actor="simulator",
                note=f"Simulated transition {prev_status} -> {next_status}",
                created_at=event_time,
            )
            .on_conflict_do_nothing(constraint="uq_order_events_order_status")
        )
        session.execute(stmt)
        order.status = next_status
        order.status_updated_at = event_time

    session.flush()
    return order


def advance_all_active_orders(
    session: Session,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> int:
    """Advance all non-terminal orders; safe for periodic background or batch execution."""
    active_ids = list(
        session.scalars(
            select(Order.id).where(Order.status.notin_(list(TERMINAL_STATUSES)))
        ).all()
    )
    updated = 0
    for oid in active_ids:
        before = session.scalar(select(Order.status).where(Order.id == oid))
        order = advance_order_lifecycle(session, oid, now=now, settings=settings)
        if order is not None and order.status != before:
            updated += 1
    session.flush()
    return updated
