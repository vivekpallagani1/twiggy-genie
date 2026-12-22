"""Cart REST endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.db.session import get_db
from app.schemas.cart import AddToCartRequest, CartOut, UpdateCartItemRequest
from app.services import cart_service

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOut, status_code=status.HTTP_200_OK)
def get_cart(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    return cart_service.view_cart(session, principal.user)


@router.post("/items", response_model=CartOut, status_code=status.HTTP_201_CREATED)
def add_item_to_cart(
    payload: AddToCartRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    return cart_service.add_to_cart(
        session,
        principal.user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        address_id=payload.address_id,
        constraints=payload.constraints,
    )


@router.patch("/items/{item_id}", response_model=CartOut, status_code=status.HTTP_200_OK)
def update_item_in_cart(
    item_id: UUID,
    payload: UpdateCartItemRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    return cart_service.update_cart_item(
        session, principal.user, item_id=item_id, quantity=payload.quantity
    )


@router.delete("/items/{item_id}", response_model=CartOut, status_code=status.HTTP_200_OK)
def remove_item_from_cart(
    item_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    return cart_service.remove_from_cart(session, principal.user, item_id=item_id)


@router.delete("", response_model=CartOut, status_code=status.HTTP_200_OK)
def clear_active_cart(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    return cart_service.clear_cart(session, principal.user)


@router.delete("/constraints", response_model=CartOut, status_code=status.HTTP_200_OK)
def reset_active_cart_constraints(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> CartOut:
    """Explicitly clear request-level constraints (trusted user:web only)."""
    return cart_service.reset_cart_constraints(session, principal.user)
