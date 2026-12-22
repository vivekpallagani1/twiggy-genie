from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    CONFIRMATION_STATUS_VALUES,
    FIRST_APPROVAL_STATUS_VALUES,
    ORDER_STATUS_VALUES,
    SECOND_APPROVAL_STATUS_VALUES,
    VEG_TYPE_VALUES,
    sql_in_list,
)


class Confirmation(Base):
    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint(
            f"status IN {sql_in_list(CONFIRMATION_STATUS_VALUES)}", name="status_valid"
        ),
        CheckConstraint(
            f"first_approval_status IN {sql_in_list(FIRST_APPROVAL_STATUS_VALUES)}",
            name="first_approval_status_valid",
        ),
        CheckConstraint(
            f"second_approval_status IN {sql_in_list(SECOND_APPROVAL_STATUS_VALUES)}",
            name="second_approval_status_valid",
        ),
        CheckConstraint("subtotal_paise >= 0", name="subtotal_non_negative"),
        CheckConstraint("delivery_fee_paise >= 0", name="delivery_fee_non_negative"),
        CheckConstraint("tax_paise >= 0", name="tax_non_negative"),
        CheckConstraint(
            "total_paise = subtotal_paise + delivery_fee_paise + tax_paise",
            name="total_matches_components",
        ),
        CheckConstraint("cart_version >= 1", name="cart_version_positive"),
        CheckConstraint("profile_version >= 1", name="profile_version_positive"),
        CheckConstraint("address_version >= 1", name="address_version_positive"),
    )

    # Secure random confirmation identifier (e.g., cnf_<secrets.token_urlsafe(24)>)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cart_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("carts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    address_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("addresses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    address_version: Mapped[int] = mapped_column(Integer, nullable=False)
    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    address_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    constraints_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    subtotal_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), default=0
    )
    tax_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), default=0
    )
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    requires_high_value_confirm: Mapped[bool] = mapped_column(Boolean, nullable=False)
    high_value_challenge_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    high_value_challenge_issued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    first_approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'PENDING'"), default="PENDING"
    )
    first_approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_approval_source: Mapped[str | None] = mapped_column(String(40), nullable=True)

    second_approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'NOT_REQUIRED'"), default="NOT_REQUIRED"
    )
    second_approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    second_approval_source: Mapped[str | None] = mapped_column(String(40), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'PENDING'"), default="PENDING"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(f"status IN {sql_in_list(ORDER_STATUS_VALUES)}", name="status_valid"),
        CheckConstraint("subtotal_paise >= 0", name="subtotal_non_negative"),
        CheckConstraint("delivery_fee_paise >= 0", name="delivery_fee_non_negative"),
        CheckConstraint("tax_paise >= 0", name="tax_non_negative"),
        CheckConstraint(
            "total_paise = subtotal_paise + delivery_fee_paise + tax_paise",
            name="total_matches_components",
        ),
        CheckConstraint("eta_minutes > 0", name="eta_positive"),
        CheckConstraint("prep_minutes > 0", name="prep_positive"),
        CheckConstraint("travel_minutes > 0", name="travel_positive"),
        CheckConstraint("distance_km >= 0", name="distance_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # UNIQUE prevents converting the same cart into two orders.
    cart_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("carts.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    restaurant_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    confirmation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("confirmations.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    address_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    subtotal_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), default=0
    )
    tax_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"), default=0
    )
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    travel_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    distance_km: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            f"veg_type_snapshot IN {sql_in_list(VEG_TYPE_VALUES)}", name="veg_type_valid"
        ),
        CheckConstraint("spice_level_snapshot BETWEEN 0 AND 5", name="spice_level_range"),
        CheckConstraint("prep_minutes_snapshot > 0", name="prep_minutes_positive"),
        CheckConstraint("quantity BETWEEN 1 AND 50", name="quantity_range"),
        CheckConstraint("unit_price_paise > 0", name="unit_price_positive"),
        CheckConstraint(
            "line_total_paise = unit_price_paise * quantity", name="line_total_matches"
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dish_id: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dish_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    veg_type_snapshot: Mapped[str] = mapped_column(String(10), nullable=False)
    jain_friendly_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False)
    spice_level_snapshot: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    prep_minutes_snapshot: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    allergens_snapshot: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb"), default=list
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(f"to_status IN {sql_in_list(ORDER_STATUS_VALUES)}", name="to_status_valid"),
        # Guarantees duplicate-proof lifecycle transitions across restarts / concurrent workers.
        UniqueConstraint("order_id", "to_status", name="uq_order_events_order_status"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    actor: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    order: Mapped[Order] = relationship(back_populates="events")
