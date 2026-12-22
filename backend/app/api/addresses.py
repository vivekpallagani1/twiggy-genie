"""User delivery address REST endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedPrincipal, require_web_user
from app.db.session import get_db
from app.schemas.address import AddressCreateRequest, AddressResponse, AddressUpdateRequest
from app.services import address_service

router = APIRouter(prefix="/api/addresses", tags=["addresses"])


@router.get("", response_model=list[AddressResponse], status_code=status.HTTP_200_OK)
def list_my_addresses(
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> list[AddressResponse]:
    return address_service.list_addresses(session, principal.user)


@router.post("", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def create_my_address(
    payload: AddressCreateRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> AddressResponse:
    return address_service.create_address(session, principal.user, payload)


@router.patch("/{address_id}", response_model=AddressResponse, status_code=status.HTTP_200_OK)
def update_my_address(
    address_id: UUID,
    payload: AddressUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> AddressResponse:
    return address_service.update_address(session, principal.user, address_id, payload)


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_address(
    address_id: UUID,
    principal: AuthenticatedPrincipal = Depends(require_web_user),
    session: Session = Depends(get_db),
) -> Response:
    address_service.delete_address(session, principal.user, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
