"""Repository for strictly user-scoped delivery addresses."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.cart import Cart
from app.models.order import Confirmation
from app.models.user import Address


class AddressRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_active_by_user(self, user_id: UUID) -> list[Address]:
        stmt = (
            select(Address)
            .where(Address.user_id == user_id, Address.deleted_at.is_(None))
            .order_by(Address.is_default.desc(), Address.created_at.asc())
        )
        return list(self.session.scalars(stmt).all())

    def get_active_by_id_for_user(self, address_id: UUID, user_id: UUID) -> Address | None:
        stmt = select(Address).where(
            Address.id == address_id,
            Address.user_id == user_id,
            Address.deleted_at.is_(None),
        )
        return self.session.scalar(stmt)

    def get_active_by_id_for_user_for_update(
        self, address_id: UUID, user_id: UUID
    ) -> Address | None:
        stmt = (
            select(Address)
            .where(
                Address.id == address_id,
                Address.user_id == user_id,
                Address.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(stmt)

    def get_default_active_for_user(self, user_id: UUID) -> Address | None:
        stmt = select(Address).where(
            Address.user_id == user_id,
            Address.is_default.is_(True),
            Address.deleted_at.is_(None),
        )
        return self.session.scalar(stmt)

    def count_active_by_user(self, user_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Address)
            .where(Address.user_id == user_id, Address.deleted_at.is_(None))
        )
        return int(self.session.scalar(stmt) or 0)

    def clear_default_for_user(self, user_id: UUID) -> None:
        stmt = (
            update(Address)
            .where(Address.user_id == user_id, Address.is_default.is_(True))
            .values(is_default=False)
        )
        self.session.execute(stmt)
        self.session.flush()

    def create_address(
        self,
        *,
        user_id: UUID,
        label: str | None,
        address_line: str,
        city: str,
        lat: float,
        lng: float,
        is_default: bool,
    ) -> Address:
        address = Address(
            user_id=user_id,
            label=label,
            address_line=address_line,
            city=city,
            lat=lat,
            lng=lng,
            is_default=is_default,
            version=1,
        )
        self.session.add(address)
        self.session.flush()
        return address

    def has_confirmation_references(self, address_id: UUID) -> bool:
        stmt = (
            select(func.count())
            .select_from(Confirmation)
            .where(Confirmation.address_id == address_id)
        )
        return (self.session.scalar(stmt) or 0) > 0

    def invalidate_pending_confirmations_for_address(self, address_id: UUID) -> int:
        stmt = (
            update(Confirmation)
            .where(Confirmation.address_id == address_id, Confirmation.status == "PENDING")
            .values(status="INVALIDATED")
        )
        result = self.session.execute(stmt)
        return int(result.rowcount or 0)

    def clear_active_cart_address_ref(self, address_id: UUID) -> None:
        stmt = (
            update(Cart)
            .where(Cart.address_id == address_id, Cart.status == "ACTIVE")
            .values(address_id=None)
        )
        self.session.execute(stmt)

    def soft_delete_address(self, address: Address, deleted_at: datetime) -> None:
        address.deleted_at = deleted_at
        address.is_default = False
        address.version += 1
        self.session.flush()

    def hard_delete_address(self, address: Address) -> None:
        self.session.delete(address)
        self.session.flush()

    def get_most_recent_active_for_user(
        self, user_id: UUID, exclude_address_id: UUID | None = None
    ) -> Address | None:
        stmt = select(Address).where(Address.user_id == user_id, Address.deleted_at.is_(None))
        if exclude_address_id is not None:
            stmt = stmt.where(Address.id != exclude_address_id)
        stmt = stmt.order_by(Address.updated_at.desc(), Address.created_at.desc()).limit(1)
        return self.session.scalar(stmt)
