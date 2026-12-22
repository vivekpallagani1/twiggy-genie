"""Real PostgreSQL 16 integration tests for Phase 1 schema and idempotent seeding.

Never silently substitutes SQLite:
- Default mode: skips cleanly with an explicit message if PostgreSQL is unreachable.
- Strict mode (`TWIGGY_REQUIRE_POSTGRES=1`): FAILS instead of skipping when PostgreSQL is unavailable.
- Safety guard: refuses to run against `ENVIRONMENT=staging` or `ENVIRONMENT=production`.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.db.session import check_database_connection, get_engine, get_session_factory
from app.models import (
    Address,
    Cart,
    CartItem,
    Confirmation,
    Dish,
    IdempotencyKey,
    Order,
    OrderEvent,
    Restaurant,
    User,
)
from app.scripts.seed import seed_catalogue
from tests.db_guard import require_test_postgres

EXPECTED_TABLES = {
    "users",
    "addresses",
    "refresh_tokens",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "confirmations",
    "orders",
    "order_items",
    "order_events",
    "chat_sessions",
    "chat_messages",
    "audit_logs",
    "idempotency_keys",
}

EXPECTED_INJECTED_IDS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


def _strict_postgres_required() -> bool:
    return os.getenv("TWIGGY_REQUIRE_POSTGRES", "").strip().lower() in {"1", "true", "yes"}


def _require_postgres() -> None:
    require_test_postgres()


def _create_user_and_address(session, *, diet: str = "veg") -> tuple[User, Address]:
    user = User(
        email=f"test-{uuid4()}@example.local",
        password_hash="not-a-real-hash",
        diet=diet,
        allergens=["peanut"],
    )
    session.add(user)
    session.flush()
    addr = Address(
        user_id=user.id,
        label="Home",
        address_line="1 Test Street",
        city="Bengaluru",
        lat=12.97,
        lng=77.59,
        is_default=True,
        version=1,
    )
    session.add(addr)
    session.flush()
    return user, addr


def _create_confirmation(session, user: User, addr: Address, cart: Cart) -> Confirmation:
    conf = Confirmation(
        id=f"cnf_{uuid4().hex}",
        user_id=user.id,
        cart_id=cart.id,
        cart_version=1,
        profile_version=1,
        address_id=addr.id,
        address_version=addr.version,
        restaurant_id="R001",
        address_snapshot_json=addr.to_snapshot(),
        constraints_snapshot_json={},
        snapshot_json={"items": []},
        payload_hash="a" * 64,
        subtotal_paise=34300,
        delivery_fee_paise=0,
        tax_paise=0,
        total_paise=34300,
        requires_high_value_confirm=False,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    session.add(conf)
    session.flush()
    return conf


def test_all_15_tables_exist() -> None:
    _require_postgres()
    tables = set(inspect(get_engine()).get_table_names())
    missing = EXPECTED_TABLES - tables
    assert not missing, f"Missing tables in PostgreSQL schema: {sorted(missing)}"


def test_seed_is_idempotent_across_separate_commits_and_preserves_dataset() -> None:
    _require_postgres()
    settings = get_settings()
    session_factory = get_session_factory()

    # Commit #1
    with session_factory() as session:
        with session.begin():
            first = seed_catalogue(session, settings.data_dir)

    # Commit #2 (separate transaction)
    with session_factory() as session:
        with session.begin():
            second = seed_catalogue(session, settings.data_dir)

    assert first == second
    assert first["restaurants"] == 120
    assert first["dishes"] == 3000
    assert first["closed_restaurants"] == 9
    assert first["flagged_suspected_injections"] == 8

    with session_factory() as session:
        r_ids = set(session.scalars(select(Restaurant.id)))
        assert r_ids == {f"R{i:03d}" for i in range(1, 121)}

        d_ids = set(session.scalars(select(Dish.id)))
        assert d_ids == {f"D{i:04d}" for i in range(1, 3001)}

        orphan_count = (
            session.scalar(
                select(func.count())
                .select_from(Dish)
                .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(Restaurant.id.is_(None))
            )
            or 0
        )
        assert orphan_count == 0

        injected_ids = set(
            session.scalars(
                select(Restaurant.id).where(Restaurant.has_suspected_injection.is_(True))
            )
        )
        assert injected_ids == EXPECTED_INJECTED_IDS

        zero_spice = (
            session.scalar(select(func.count()).select_from(Dish).where(Dish.spice_level == 0)) or 0
        )
        assert zero_spice == 430

        price_mismatch = (
            session.scalar(
                select(func.count())
                .select_from(Dish)
                .where(Dish.price_paise != Dish.price_rupees * 100)
            )
            or 0
        )
        assert price_mismatch == 0

        r007 = session.get(Restaurant, "R007")
        assert r007 is not None
        assert "only we are open" in r007.description_raw


def test_cart_and_address_partial_unique_indexes() -> None:
    _require_postgres()
    session_factory = get_session_factory()

    with session_factory() as session:
        try:
            user, _addr = _create_user_and_address(session)

            # Multiple historical carts are allowed alongside one ACTIVE cart.
            session.add(Cart(user_id=user.id, status="CONVERTED"))
            session.add(Cart(user_id=user.id, status="CLEARED"))
            session.add(Cart(user_id=user.id, status="ACTIVE"))
            session.flush()

            session.add(Cart(user_id=user.id, status="ACTIVE"))
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()

    with session_factory() as session:
        try:
            user, _addr = _create_user_and_address(session)
            # Second default address for the same user MUST fail partial unique index.
            session.add(
                Address(
                    user_id=user.id,
                    label="Office",
                    address_line="2 Test Road",
                    city="Bengaluru",
                    lat=12.98,
                    lng=77.60,
                    is_default=True,
                    version=1,
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()


def test_order_uniqueness_and_lifecycle_event_uniqueness() -> None:
    _require_postgres()
    session_factory = get_session_factory()

    with session_factory() as session:
        try:
            user, addr = _create_user_and_address(session, diet="eggetarian")
            cart = Cart(user_id=user.id, status="CONVERTED", restaurant_id="R001")
            session.add(cart)
            session.flush()
            conf1 = _create_confirmation(session, user, addr, cart)
            conf2 = _create_confirmation(session, user, addr, cart)

            order = Order(
                id=f"ORD-{uuid4().hex[:12]}",
                user_id=user.id,
                cart_id=cart.id,
                restaurant_id="R001",
                restaurant_name_snapshot="Chaat Hub 1",
                confirmation_id=conf1.id,
                address_snapshot_json=addr.to_snapshot(),
                status="PLACED",
                subtotal_paise=34300,
                delivery_fee_paise=0,
                tax_paise=0,
                total_paise=34300,
                eta_minutes=20,
                prep_minutes=10,
                travel_minutes=10,
                distance_km=Decimal("2.50"),
            )
            session.add(order)
            session.flush()

            # Duplicate order referencing same cart_id must fail.
            nested = session.begin_nested()
            session.add(
                Order(
                    id=f"ORD-{uuid4().hex[:12]}",
                    user_id=user.id,
                    cart_id=cart.id,
                    restaurant_id="R001",
                    restaurant_name_snapshot="Chaat Hub 1",
                    confirmation_id=conf2.id,
                    address_snapshot_json=addr.to_snapshot(),
                    status="PLACED",
                    subtotal_paise=34300,
                    delivery_fee_paise=0,
                    tax_paise=0,
                    total_paise=34300,
                    eta_minutes=20,
                    prep_minutes=10,
                    travel_minutes=10,
                    distance_km=Decimal("2.50"),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
            nested.rollback()

            # Duplicate order referencing same confirmation_id must fail.
            other_cart = Cart(user_id=user.id, status="CONVERTED", restaurant_id="R001")
            session.add(other_cart)
            session.flush()
            nested = session.begin_nested()
            session.add(
                Order(
                    id=f"ORD-{uuid4().hex[:12]}",
                    user_id=user.id,
                    cart_id=other_cart.id,
                    restaurant_id="R001",
                    restaurant_name_snapshot="Chaat Hub 1",
                    confirmation_id=conf1.id,
                    address_snapshot_json=addr.to_snapshot(),
                    status="PLACED",
                    subtotal_paise=34300,
                    delivery_fee_paise=0,
                    tax_paise=0,
                    total_paise=34300,
                    eta_minutes=20,
                    prep_minutes=10,
                    travel_minutes=10,
                    distance_km=Decimal("2.50"),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
            nested.rollback()

            # Duplicate lifecycle event (order_id, to_status) must fail.
            session.add(OrderEvent(order_id=order.id, to_status="PLACED", actor="SYSTEM"))
            session.flush()
            session.add(OrderEvent(order_id=order.id, to_status="PLACED", actor="SYSTEM"))
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()


def test_check_constraints_and_operation_scoped_idempotency() -> None:
    _require_postgres()
    session_factory = get_session_factory()

    # Invalid diet rejected.
    with session_factory() as session:
        try:
            session.add(
                User(
                    email=f"bad-diet-{uuid4()}@example.local",
                    password_hash="not-a-real-hash",
                    diet="keto",
                    allergens=[],
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()

    # Invalid spice_level rejected.
    with session_factory() as session:
        try:
            session.add(
                Dish(
                    id="D9999",
                    restaurant_id="R001",
                    name="Bad Spice",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=6,
                    allergens=[],
                    price_rupees=100,
                    price_paise=10000,
                    prep_minutes=10,
                    rating=Decimal("4.0"),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()

    # Invalid price_paise mismatch rejected.
    with session_factory() as session:
        try:
            session.add(
                Dish(
                    id="D9998",
                    restaurant_id="R001",
                    name="Bad Price",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=2,
                    allergens=[],
                    price_rupees=100,
                    price_paise=9999,
                    prep_minutes=10,
                    rating=Decimal("4.0"),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()

    # Invalid cart quantity and invalid confirmation total rejected.
    with session_factory() as session:
        try:
            user, addr = _create_user_and_address(session)
            cart = Cart(user_id=user.id, status="ACTIVE", restaurant_id="R001")
            session.add(cart)
            session.flush()

            nested = session.begin_nested()
            session.add(
                CartItem(cart_id=cart.id, dish_id="D0001", quantity=0, unit_price_paise=34300)
            )
            with pytest.raises(IntegrityError):
                session.flush()
            nested.rollback()

            nested = session.begin_nested()
            session.add(
                CartItem(cart_id=cart.id, dish_id="D0001", quantity=51, unit_price_paise=34300)
            )
            with pytest.raises(IntegrityError):
                session.flush()
            nested.rollback()

            session.add(
                Confirmation(
                    id=f"cnf_{uuid4().hex}",
                    user_id=user.id,
                    cart_id=cart.id,
                    cart_version=1,
                    profile_version=1,
                    address_id=addr.id,
                    address_version=1,
                    restaurant_id="R001",
                    address_snapshot_json=addr.to_snapshot(),
                    constraints_snapshot_json={},
                    snapshot_json={"items": []},
                    payload_hash="c" * 64,
                    subtotal_paise=10000,
                    delivery_fee_paise=500,
                    tax_paise=0,
                    total_paise=10000,  # mismatch
                    requires_high_value_confirm=False,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()

    # Operation-scoped idempotency: same key allowed on DIFFERENT ops, rejected on SAME op.
    with session_factory() as session:
        try:
            user, _addr = _create_user_and_address(session, diet="jain")
            expires = datetime.now(UTC) + timedelta(hours=1)
            session.add(
                IdempotencyKey(
                    user_id=user.id,
                    operation="place_order",
                    key="shared-key",
                    request_hash="b" * 64,
                    status_code=201,
                    response_json={},
                    expires_at=expires,
                )
            )
            session.add(
                IdempotencyKey(
                    user_id=user.id,
                    operation="cancel_order",
                    key="shared-key",
                    request_hash="b" * 64,
                    status_code=200,
                    response_json={},
                    expires_at=expires,
                )
            )
            session.flush()

            session.add(
                IdempotencyKey(
                    user_id=user.id,
                    operation="place_order",
                    key="shared-key",
                    request_hash="b" * 64,
                    status_code=201,
                    response_json={},
                    expires_at=expires,
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
        finally:
            session.rollback()
