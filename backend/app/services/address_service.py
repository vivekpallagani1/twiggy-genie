"""Domain service for strictly user-scoped delivery address management."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.normalization import get_city_centroid
from app.models.user import Address, User
from app.repositories.address_repo import AddressRepository
from app.repositories.user_repo import UserRepository
from app.schemas.address import AddressCreateRequest, AddressResponse, AddressUpdateRequest


def to_address_response(address: Address) -> AddressResponse:
    return AddressResponse(
        id=address.id,
        label=address.label,
        address_line=address.address_line,
        city=address.city,
        lat=address.lat,
        lng=address.lng,
        is_default=address.is_default,
        version=address.version,
        created_at=address.created_at,
        updated_at=address.updated_at,
    )


def list_addresses(session: Session, user: User) -> list[AddressResponse]:
    repo = AddressRepository(session)
    return [to_address_response(addr) for addr in repo.list_active_by_user(user.id)]


def create_address(
    session: Session, user: User, payload: AddressCreateRequest
) -> AddressResponse:
    UserRepository(session).get_by_id_for_update(user.id)
    repo = AddressRepository(session)
    existing_count = repo.count_active_by_user(user.id)
    make_default = payload.is_default or existing_count == 0

    if payload.lat is not None and payload.lng is not None:
        lat, lng = payload.lat, payload.lng
    else:
        lat, lng = get_city_centroid(payload.city)

    if make_default:
        repo.clear_default_for_user(user.id)

    address = repo.create_address(
        user_id=user.id,
        label=payload.label,
        address_line=payload.address_line,
        city=payload.city,
        lat=lat,
        lng=lng,
        is_default=make_default,
    )
    session.commit()
    session.refresh(address)
    return to_address_response(address)


def update_address(
    session: Session,
    user: User,
    address_id: UUID,
    payload: AddressUpdateRequest,
) -> AddressResponse:
    repo = AddressRepository(session)
    user_repo = UserRepository(session)
    user_repo.get_by_id_for_update(user.id)
    address = repo.get_active_by_id_for_user_for_update(address_id, user.id)
    if address is None:
        raise AppError(
            status_code=404,
            code="ADDRESS_NOT_FOUND",
            message="Address not found.",
        )

    fields_set = payload.model_fields_set
    delivery_changed = False

    if "label" in fields_set:
        address.label = payload.label

    if "address_line" in fields_set and payload.address_line is not None:
        if payload.address_line != address.address_line:
            address.address_line = payload.address_line
            delivery_changed = True

    if "city" in fields_set and payload.city is not None:
        if payload.city != address.city:
            address.city = payload.city
            delivery_changed = True
            # If city changed without explicit new coordinates, refresh centroid coordinates.
            if "lat" not in fields_set and "lng" not in fields_set:
                address.lat, address.lng = get_city_centroid(payload.city)

    if "lat" in fields_set and payload.lat is not None and payload.lng is not None:
        if payload.lat != address.lat or payload.lng != address.lng:
            address.lat = payload.lat
            address.lng = payload.lng
            delivery_changed = True

    if "is_default" in fields_set and payload.is_default is True and not address.is_default:
        repo.clear_default_for_user(user.id)
        address.is_default = True

    invalidated_count = 0
    if delivery_changed:
        address.version += 1
        invalidated_count = repo.invalidate_pending_confirmations_for_address(address.id)

    user_repo.write_audit_log(
        user_id=user.id,
        action="ADDRESS_UPDATED",
        channel="web",
        outcome="ALLOW",
        resource_type="address",
        resource_id=str(address.id),
        detail={
            "delivery_changed": delivery_changed,
            "version": address.version,
            "invalidated_confirmations": invalidated_count,
        },
    )
    session.commit()
    session.refresh(address)
    return to_address_response(address)


def delete_address(session: Session, user: User, address_id: UUID) -> None:
    repo = AddressRepository(session)
    user_repo = UserRepository(session)
    user_repo.get_by_id_for_update(user.id)
    address = repo.get_active_by_id_for_user_for_update(address_id, user.id)
    if address is None:
        raise AppError(
            status_code=404,
            code="ADDRESS_NOT_FOUND",
            message="Address not found.",
        )

    was_default = address.is_default
    invalidated_count = repo.invalidate_pending_confirmations_for_address(address.id)
    repo.clear_active_cart_address_ref(address.id)

    has_confirmations = repo.has_confirmation_references(address.id)
    if has_confirmations:
        repo.soft_delete_address(address, datetime.now(UTC))
        deletion_mode = "soft_delete"
    else:
        repo.hard_delete_address(address)
        deletion_mode = "hard_delete"

    if was_default:
        fallback = repo.get_most_recent_active_for_user(user.id, exclude_address_id=address_id)
        if fallback is not None:
            fallback.is_default = True

    user_repo.write_audit_log(
        user_id=user.id,
        action="ADDRESS_DELETED",
        channel="web",
        outcome="ALLOW",
        resource_type="address",
        resource_id=str(address_id),
        detail={
            "mode": deletion_mode,
            "invalidated_confirmations": invalidated_count,
        },
    )
    session.commit()
