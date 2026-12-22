"""Repository for user-scoped active and historical carts."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.models.cart import Cart, CartItem
from app.models.order import Confirmation


class CartRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_active_cart(self, user_id: UUID) -> Cart | None:
        stmt = (
            select(Cart)
            .where(Cart.user_id == user_id, Cart.status == "ACTIVE")
            .options(selectinload(Cart.items))
        )
        return self.session.scalar(stmt)

    def get_active_cart_for_update(self, user_id: UUID) -> Cart | None:
        stmt = (
            select(Cart)
            .where(Cart.user_id == user_id, Cart.status == "ACTIVE")
            .with_for_update()
            .execution_options(populate_existing=True)
            .options(selectinload(Cart.items))
        )
        return self.session.scalar(stmt)

    def create_active_cart(
        self,
        *,
        user_id: UUID,
        restaurant_id: str | None,
        address_id: UUID | None,
        constraints_json: dict,
    ) -> Cart:
        cart = Cart(
            user_id=user_id,
            restaurant_id=restaurant_id,
            address_id=address_id,
            status="ACTIVE",
            version=1,
            constraints_json=constraints_json,
        )
        self.session.add(cart)
        self.session.flush()
        return cart

    def get_item_by_id(self, cart_id: UUID, item_id: UUID) -> CartItem | None:
        stmt = select(CartItem).where(CartItem.cart_id == cart_id, CartItem.id == item_id)
        return self.session.scalar(stmt)

    def get_item_by_dish(self, cart_id: UUID, dish_id: str) -> CartItem | None:
        stmt = select(CartItem).where(CartItem.cart_id == cart_id, CartItem.dish_id == dish_id)
        return self.session.scalar(stmt)

    def invalidate_pending_confirmations_for_cart(self, cart_id: UUID) -> int:
        stmt = (
            update(Confirmation)
            .where(Confirmation.cart_id == cart_id, Confirmation.status == "PENDING")
            .values(status="INVALIDATED")
        )
        result = self.session.execute(stmt)
        return int(result.rowcount or 0)
