"""Shared order preview, trusted approval, atomic placement, tracking, and cancellation services."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.guardrails.safety import (
    check_allergen_compatibility,
    check_diet_compatibility,
    check_explicit_budget,
    check_restaurant_open,
    check_spice_bounds,
    requires_high_value_confirmation,
)
from app.models.cart import Cart
from app.models.catalogue import Dish, Restaurant
from app.models.order import Confirmation, Order, OrderEvent, OrderItem
from app.models.system import IdempotencyKey
from app.models.user import Address, User
from app.repositories.address_repo import AddressRepository
from app.repositories.cart_repo import CartRepository
from app.repositories.user_repo import UserRepository
from app.schemas.order import (
    ApprovalResponse,
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewResponse,
    PreviewLineItemOut,
)
from app.services.eta_service import estimate_delivery_eta
from app.services.pricing_service import calculate_pricing
from app.services.simulator_service import advance_order_lifecycle

PlacementChannel = Literal["web_trusted", "mcp_external", "agent_internal"]
ALLOWED_PLACEMENT_CHANNELS: tuple[str, ...] = ("web_trusted", "mcp_external", "agent_internal")
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})


def _canonical_payload_hash(
    *,
    user_id: UUID,
    cart_id: UUID,
    cart_version: int,
    profile_version: int,
    address_id: UUID,
    address_version: int,
    address_snapshot: dict[str, Any],
    constraints_snapshot: dict[str, Any],
    canonical_items: list[dict[str, Any]],
    subtotal_paise: int,
    delivery_fee_paise: int,
    tax_paise: int,
    total_paise: int,
) -> str:
    payload = {
        "user_id": str(user_id),
        "cart_id": str(cart_id),
        "cart_version": cart_version,
        "profile_version": profile_version,
        "address_id": str(address_id),
        "address_version": address_version,
        "address_snapshot": address_snapshot,
        "constraints_snapshot": constraints_snapshot,
        "items": canonical_items,
        "subtotal_paise": subtotal_paise,
        "delivery_fee_paise": delivery_fee_paise,
        "tax_paise": tax_paise,
        "total_paise": total_paise,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_live_cart_for_order(
    session: Session,
    *,
    user: User,
    cart: Cart,
    address: Address,
    settings: Settings,
) -> tuple[Restaurant, list[tuple[Dish, int]], Any, Any, list[dict[str, Any]]]:
    if not cart.items or cart.restaurant_id is None:
        raise AppError(status_code=422, code="CART_EMPTY", message="Your cart is empty.")

    restaurant = session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise AppError(status_code=404, code="RESTAURANT_NOT_FOUND", message="Restaurant not found.")

    check_restaurant_open(is_open=restaurant.is_open, restaurant_name=restaurant.name)

    constraints = dict(cart.constraints_json or {})
    requested_diet = constraints.get("requested_diet")
    extra_allergens = constraints.get("extra_allergens") or []
    min_spice = constraints.get("min_spice_level")
    max_spice = constraints.get("max_spice_level")

    dish_lines: list[tuple[Dish, int]] = []
    pricing_inputs: list[tuple[str, int, int]] = []
    prep_list: list[int] = []
    total_qty = 0

    for item in sorted(cart.items, key=lambda i: i.dish_id):
        dish = session.get(Dish, item.dish_id)
        if dish is None:
            raise AppError(
                status_code=404,
                code="DISH_NOT_FOUND",
                message=f"Dish '{item.dish_id}' is no longer available.",
            )
        check_diet_compatibility(
            user_diet=user.diet,
            requested_diet=requested_diet,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_name=dish.name,
        )
        check_allergen_compatibility(
            user_allergens=list(user.allergens or []),
            extra_allergens=extra_allergens,
            dish_allergens=list(dish.allergens or []),
            dish_name=dish.name,
        )
        check_spice_bounds(
            spice_level=dish.spice_level,
            min_spice_level=min_spice,
            max_spice_level=max_spice,
            dish_name=dish.name,
        )
        dish_lines.append((dish, item.quantity))
        pricing_inputs.append((dish.id, item.quantity, dish.price_paise))
        prep_list.append(dish.prep_minutes)
        total_qty += item.quantity

    pricing = calculate_pricing(pricing_inputs, settings=settings)
    check_explicit_budget(
        max_total_paise=constraints.get("max_total_paise"),
        projected_total_paise=pricing.total_paise,
    )

    eta = estimate_delivery_eta(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        restaurant_city=restaurant.city,
        address_lat=address.lat,
        address_lng=address.lng,
        address_city=address.city,
        item_prep_minutes=prep_list,
        total_qty=total_qty,
        settings=settings,
    )
    max_eta = constraints.get("max_eta_minutes")
    if max_eta is not None and eta.eta_minutes > max_eta:
        raise AppError(
            status_code=422,
            code="ETA_EXCEEDED",
            message=f"Estimated delivery time ({eta.eta_minutes} min) exceeds max ({max_eta} min).",
        )

    canonical_items = [
        {
            "dish_id": dish.id,
            "dish_name": dish.name,
            "quantity": qty,
            "unit_price_paise": dish.price_paise,
            "line_total_paise": dish.price_paise * qty,
        }
        for dish, qty in dish_lines
    ]
    return restaurant, dish_lines, pricing, eta, canonical_items


def _verify_confirmation_bindings(
    session: Session,
    *,
    conf: Confirmation,
    user: User,
    cart: Cart,
    address: Address,
    settings: Settings,
    now: datetime,
) -> tuple[Restaurant, list[tuple[Dish, int]], Any, Any]:
    if conf.user_id != user.id:
        raise AppError(status_code=404, code="CONFIRMATION_NOT_FOUND", message="Confirmation not found.")

    if conf.status == "CONSUMED":
        raise AppError(
            status_code=409,
            code="CONFIRMATION_ALREADY_USED",
            message="Confirmation has already been used to place an order.",
        )
    if conf.status == "INVALIDATED":
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="Confirmation was invalidated because cart, profile, or address changed. Please preview again.",
        )
    if conf.status == "EXPIRED" or conf.expires_at <= now:
        if conf.status == "PENDING":
            conf.status = "EXPIRED"
            session.commit()
        raise AppError(
            status_code=409,
            code="CONFIRMATION_EXPIRED",
            message="Confirmation has expired. Please preview your order again.",
        )
    if conf.status != "PENDING":
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="Confirmation is no longer valid.",
        )

    if (
        conf.cart_id != cart.id
        or conf.cart_version != cart.version
        or conf.profile_version != user.profile_version
        or conf.address_id != address.id
        or conf.address_version != address.version
    ):
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="State changed since preview (cart, profile, or address). Please preview again.",
        )

    restaurant, dish_lines, pricing, eta, canonical_items = _validate_live_cart_for_order(
        session, user=user, cart=cart, address=address, settings=settings
    )
    address_snapshot = address.to_snapshot()
    constraints_snapshot = dict(cart.constraints_json or {})
    live_hash = _canonical_payload_hash(
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        profile_version=user.profile_version,
        address_id=address.id,
        address_version=address.version,
        address_snapshot=address_snapshot,
        constraints_snapshot=constraints_snapshot,
        canonical_items=canonical_items,
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        total_paise=pricing.total_paise,
    )
    if live_hash != conf.payload_hash:
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="Order snapshot or prices changed since preview. Please preview again.",
        )
    return restaurant, dish_lines, pricing, eta


def preview_order(
    session: Session, user: User, *, address_id: UUID | None = None
) -> OrderPreviewResponse:
    settings = get_settings()
    locked_user = UserRepository(session).get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user

    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)
    if cart is None or not cart.items:
        raise AppError(status_code=422, code="CART_EMPTY", message="Your cart is empty.")

    addr_repo = AddressRepository(session)
    target_addr_id = address_id or cart.address_id
    if target_addr_id is not None:
        address = addr_repo.get_active_by_id_for_user_for_update(target_addr_id, user.id)
    else:
        default_addr = addr_repo.get_default_active_for_user(user.id)
        address = (
            addr_repo.get_active_by_id_for_user_for_update(default_addr.id, user.id)
            if default_addr is not None
            else None
        )

    if address is None:
        raise AppError(
            status_code=422,
            code="ADDRESS_REQUIRED",
            message="A valid delivery address is required before previewing an order.",
        )

    if cart.address_id != address.id:
        cart.address_id = address.id
        cart.version += 1

    restaurant, dish_lines, pricing, eta, canonical_items = _validate_live_cart_for_order(
        session, user=user, cart=cart, address=address, settings=settings
    )
    address_snapshot = address.to_snapshot()
    constraints_snapshot = dict(cart.constraints_json or {})
    payload_hash = _canonical_payload_hash(
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        profile_version=user.profile_version,
        address_id=address.id,
        address_version=address.version,
        address_snapshot=address_snapshot,
        constraints_snapshot=constraints_snapshot,
        canonical_items=canonical_items,
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        total_paise=pricing.total_paise,
    )

    high_value = requires_high_value_confirmation(
        total_paise=pricing.total_paise,
        threshold_paise=settings.high_value_threshold_paise,
    )
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.confirmation_expire_minutes)
    conf_id = f"cnf_{secrets.token_urlsafe(24)}"

    conf = Confirmation(
        id=conf_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        profile_version=user.profile_version,
        address_id=address.id,
        address_version=address.version,
        restaurant_id=restaurant.id,
        address_snapshot_json=address_snapshot,
        constraints_snapshot_json=constraints_snapshot,
        snapshot_json={"items": canonical_items, "eta_minutes": eta.eta_minutes},
        payload_hash=payload_hash,
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        total_paise=pricing.total_paise,
        requires_high_value_confirm=high_value,
        first_approval_status="PENDING",
        second_approval_status="PENDING" if high_value else "NOT_REQUIRED",
        status="PENDING",
        expires_at=expires_at,
    )
    session.add(conf)
    UserRepository(session).write_audit_log(
        user_id=user.id,
        action="ORDER_PREVIEW",
        channel="commerce",
        outcome="ALLOW",
        resource_type="confirmation",
        resource_id=conf_id,
        detail={"total_paise": pricing.total_paise, "requires_high_value_confirm": high_value},
    )
    session.commit()

    return OrderPreviewResponse(
        confirmation_id=conf_id,
        expires_at=expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=[
            PreviewLineItemOut(
                dish_id=item["dish_id"],
                dish_name=item["dish_name"],
                quantity=item["quantity"],
                unit_price_paise=item["unit_price_paise"],
                unit_price_rupees=item["unit_price_paise"] // 100,
                line_total_paise=item["line_total_paise"],
                line_total_rupees=item["line_total_paise"] // 100,
            )
            for item in canonical_items
        ],
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        discount_paise=pricing.discount_paise,
        total_paise=pricing.total_paise,
        total_rupees=pricing.total_paise // 100,
        address_snapshot=address_snapshot,
        eta_minutes=eta.eta_minutes,
        prep_minutes=eta.prep_minutes,
        travel_minutes=eta.travel_minutes,
        distance_km=float(eta.distance_km),
        requires_high_value_confirm=high_value,
        first_approval_status=conf.first_approval_status,
        second_approval_status=conf.second_approval_status,
        dietary_and_allergen_check={
            "user_diet": user.diet,
            "user_allergens": list(user.allergens or []),
            "extra_allergens": constraints_snapshot.get("extra_allergens") or [],
            "passed": True,
        },
    )


def approve_order_first_step(
    session: Session, user: User, *, confirmation_id: str
) -> ApprovalResponse:
    settings = get_settings()
    locked_user = UserRepository(session).get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user

    conf = session.scalar(
        select(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if conf is None:
        raise AppError(status_code=404, code="CONFIRMATION_NOT_FOUND", message="Confirmation not found.")

    cart = CartRepository(session).get_active_cart_for_update(user.id)
    if cart is None:
        raise AppError(status_code=409, code="CONFIRMATION_INVALIDATED", message="Active cart not found.")
    address = AddressRepository(session).get_active_by_id_for_user_for_update(conf.address_id, user.id)
    if address is None:
        raise AppError(status_code=409, code="CONFIRMATION_INVALIDATED", message="Bound address no longer exists.")

    now = datetime.now(UTC)
    _verify_confirmation_bindings(
        session, conf=conf, user=user, cart=cart, address=address, settings=settings, now=now
    )

    conf.first_approval_status = "APPROVED"
    conf.first_approved_at = now
    conf.first_approval_source = "WEB_UI_TRUSTED"
    UserRepository(session).write_audit_log(
        user_id=user.id,
        action="ORDER_FIRST_APPROVAL",
        channel="web_trusted",
        outcome="ALLOW",
        resource_type="confirmation",
        resource_id=conf.id,
    )
    session.commit()

    return ApprovalResponse(
        confirmation_id=conf.id,
        status=conf.status,
        first_approval_status=conf.first_approval_status,
        second_approval_status=conf.second_approval_status,
        requires_high_value_confirm=conf.requires_high_value_confirm,
        ready_to_place=(not conf.requires_high_value_confirm),
    )


def approve_order_high_value(
    session: Session, user: User, *, confirmation_id: str
) -> ApprovalResponse:
    settings = get_settings()
    locked_user = UserRepository(session).get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user

    conf = session.scalar(
        select(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if conf is None:
        raise AppError(status_code=404, code="CONFIRMATION_NOT_FOUND", message="Confirmation not found.")

    if not conf.requires_high_value_confirm:
        raise AppError(
            status_code=422,
            code="HIGH_VALUE_APPROVAL_NOT_REQUIRED",
            message="This order does not require high-value second approval.",
        )
    if conf.first_approval_status != "APPROVED":
        raise AppError(
            status_code=409,
            code="FIRST_APPROVAL_REQUIRED",
            message="First approval must be completed before high-value second approval.",
        )

    cart = CartRepository(session).get_active_cart_for_update(user.id)
    if cart is None:
        raise AppError(status_code=409, code="CONFIRMATION_INVALIDATED", message="Active cart not found.")
    address = AddressRepository(session).get_active_by_id_for_user_for_update(conf.address_id, user.id)
    if address is None:
        raise AppError(status_code=409, code="CONFIRMATION_INVALIDATED", message="Bound address no longer exists.")

    now = datetime.now(UTC)
    _verify_confirmation_bindings(
        session, conf=conf, user=user, cart=cart, address=address, settings=settings, now=now
    )

    conf.second_approval_status = "APPROVED"
    conf.second_approved_at = now
    conf.second_approval_source = "WEB_UI_TRUSTED"
    UserRepository(session).write_audit_log(
        user_id=user.id,
        action="ORDER_HIGH_VALUE_APPROVAL",
        channel="web_trusted",
        outcome="ALLOW",
        resource_type="confirmation",
        resource_id=conf.id,
    )
    session.commit()

    return ApprovalResponse(
        confirmation_id=conf.id,
        status=conf.status,
        first_approval_status=conf.first_approval_status,
        second_approval_status=conf.second_approval_status,
        requires_high_value_confirm=conf.requires_high_value_confirm,
        ready_to_place=True,
    )


def _to_order_out(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name_snapshot,
        confirmation_id=order.confirmation_id,
        status=order.status,
        subtotal_paise=order.subtotal_paise,
        delivery_fee_paise=order.delivery_fee_paise,
        tax_paise=order.tax_paise,
        total_paise=order.total_paise,
        total_rupees=order.total_paise // 100,
        eta_minutes=order.eta_minutes,
        prep_minutes=order.prep_minutes,
        travel_minutes=order.travel_minutes,
        distance_km=float(order.distance_km),
        address_snapshot=dict(order.address_snapshot_json or {}),
        cancellation_reason=order.cancellation_reason,
        placed_at=order.placed_at,
        status_updated_at=order.status_updated_at,
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                dish_name=item.dish_name_snapshot,
                veg_type=item.veg_type_snapshot,
                jain_friendly=item.jain_friendly_snapshot,
                spice_level=item.spice_level_snapshot,
                allergens=list(item.allergens_snapshot or []),
                quantity=item.quantity,
                unit_price_paise=item.unit_price_paise,
                unit_price_rupees=item.unit_price_paise // 100,
                line_total_paise=item.line_total_paise,
                line_total_rupees=item.line_total_paise // 100,
            )
            for item in order.items
        ],
        events=[
            OrderEventOut(
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor=ev.actor,
                note=ev.note,
                created_at=ev.created_at,
            )
            for ev in sorted(order.events, key=lambda e: e.created_at)
        ],
    )


def place_order(
    session: Session,
    user: User,
    *,
    confirmation_id: str,
    channel: PlacementChannel,
    acknowledge_high_value: bool = False,
    idempotency_key: str | None = None,
) -> OrderOut:
    """Atomically validate confirmation + guardrails + approvals and place an order."""
    if channel not in ALLOWED_PLACEMENT_CHANNELS:
        raise AppError(
            status_code=403,
            code="INVALID_PLACEMENT_CHANNEL",
            message="Invalid placement authorization channel.",
        )

    if channel == "agent_internal":
        UserRepository(session).write_audit_log(
            user_id=user.id,
            action="ORDER_PLACE_DENIED",
            channel=channel,
            outcome="DENY",
            resource_type="confirmation",
            resource_id=confirmation_id,
            detail={"reason": "agent_internal_forbidden"},
        )
        session.commit()
        raise AppError(
            status_code=403,
            code="AGENT_PLACEMENT_FORBIDDEN",
            message="Internal AI agent cannot autonomously place orders.",
        )

    settings = get_settings()
    locked_user = UserRepository(session).get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user

    req_hash = hashlib.sha256(
        f"{confirmation_id}:{channel}:{acknowledge_high_value}".encode("utf-8")
    ).hexdigest()

    if idempotency_key:
        existing_idem = session.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.user_id == user.id,
                IdempotencyKey.operation == "place_order",
                IdempotencyKey.key == idempotency_key,
            )
        )
        if existing_idem is not None:
            if existing_idem.request_hash != req_hash:
                raise AppError(
                    status_code=409,
                    code="IDEMPOTENCY_KEY_CONFLICT",
                    message="Idempotency key was already used with a different request payload.",
                )
            return OrderOut(**existing_idem.response_json)

    conf = session.scalar(
        select(Confirmation)
        .where(Confirmation.id == confirmation_id, Confirmation.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if conf is None:
        raise AppError(status_code=404, code="CONFIRMATION_NOT_FOUND", message="Confirmation not found.")

    if conf.status == "CONSUMED":
        raise AppError(
            status_code=409,
            code="CONFIRMATION_ALREADY_USED",
            message="Confirmation has already been used to place an order.",
        )

    cart = CartRepository(session).get_active_cart_for_update(user.id)
    if cart is None or cart.id != conf.cart_id:
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="Bound active cart is no longer available.",
        )

    address = AddressRepository(session).get_active_by_id_for_user_for_update(conf.address_id, user.id)
    if address is None:
        raise AppError(
            status_code=409,
            code="CONFIRMATION_INVALIDATED",
            message="Bound delivery address is no longer active.",
        )

    now = datetime.now(UTC)
    restaurant, dish_lines, pricing, eta = _verify_confirmation_bindings(
        session, conf=conf, user=user, cart=cart, address=address, settings=settings, now=now
    )

    high_value = requires_high_value_confirmation(
        total_paise=pricing.total_paise,
        threshold_paise=settings.high_value_threshold_paise,
    )

    if channel == "web_trusted":
        if conf.first_approval_status != "APPROVED":
            raise AppError(
                status_code=409,
                code="CONFIRMATION_REQUIRED",
                message="Explicit user approval is required before placing this order.",
            )
        if high_value and conf.second_approval_status != "APPROVED":
            raise AppError(
                status_code=409,
                code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                message="Second explicit approval is required for orders exceeding INR 2,000.",
            )
    elif channel == "mcp_external":
        if high_value:
            # Server must issue and persist a high-value challenge before accepting acknowledgment,
            # preventing callers from skipping the challenge by passing acknowledge_high_value=true
            # on the initial placement attempt.
            if conf.high_value_challenge_issued_at is None:
                challenge_id = f"hvc_{secrets.token_urlsafe(12)}"
                conf.high_value_challenge_id = challenge_id
                conf.high_value_challenge_issued_at = now
                UserRepository(session).write_audit_log(
                    user_id=user.id,
                    action="HIGH_VALUE_CHALLENGE_ISSUED",
                    channel=channel,
                    outcome="DENY",
                    resource_type="confirmation",
                    resource_id=conf.id,
                    detail={
                        "high_value_challenge_id": challenge_id,
                        "total_paise": pricing.total_paise,
                    },
                )
                session.commit()
                raise AppError(
                    status_code=409,
                    code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                    message=(
                        "Order total exceeds INR 2,000 (200,000 paise). High-value confirmation "
                        "challenge issued. Obtain explicit user consent and re-call place_order "
                        "with acknowledge_high_value=true."
                    ),
                    detail={
                        "high_value_challenge_id": challenge_id,
                        "total_paise": pricing.total_paise,
                        "threshold_paise": settings.high_value_threshold_paise,
                    },
                )
            if not acknowledge_high_value:
                raise AppError(
                    status_code=409,
                    code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                    message=(
                        "Order total exceeds INR 2,000 (200,000 paise). "
                        "Re-call place_order with acknowledge_high_value=true after explicit user consent."
                    ),
                    detail={
                        "high_value_challenge_id": conf.high_value_challenge_id,
                        "total_paise": pricing.total_paise,
                        "threshold_paise": settings.high_value_threshold_paise,
                    },
                )
        conf.first_approval_status = "APPROVED"
        conf.first_approved_at = now
        conf.first_approval_source = "EXTERNAL_MCP_ACK"
        if high_value:
            conf.second_approval_status = "APPROVED"
            conf.second_approved_at = now
            conf.second_approval_source = "EXTERNAL_MCP_HIGH_VALUE_ACK"

    order_id = f"ord_{secrets.token_hex(8)}"
    order = Order(
        id=order_id,
        user_id=user.id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        restaurant_name_snapshot=restaurant.name,
        confirmation_id=conf.id,
        address_snapshot_json=address.to_snapshot(),
        status="PLACED",
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        total_paise=pricing.total_paise,
        eta_minutes=eta.eta_minutes,
        prep_minutes=eta.prep_minutes,
        travel_minutes=eta.travel_minutes,
        distance_km=eta.distance_km,
        placed_at=now,
        status_updated_at=now,
    )
    session.add(order)
    session.flush()

    for dish, qty in dish_lines:
        session.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                veg_type_snapshot=dish.veg_type,
                jain_friendly_snapshot=dish.jain_friendly,
                spice_level_snapshot=dish.spice_level,
                prep_minutes_snapshot=dish.prep_minutes,
                allergens_snapshot=list(dish.allergens or []),
                quantity=qty,
                unit_price_paise=dish.price_paise,
                line_total_paise=dish.price_paise * qty,
            )
        )

    session.add(
        OrderEvent(
            order_id=order.id,
            from_status=None,
            to_status="PLACED",
            actor=channel,
            note="Order placed",
            created_at=now,
        )
    )

    conf.status = "CONSUMED"
    conf.consumed_at = now
    cart.status = "CONVERTED"
    cart.version += 1

    UserRepository(session).write_audit_log(
        user_id=user.id,
        action="ORDER_PLACED",
        channel=channel,
        outcome="ALLOW",
        resource_type="order",
        resource_id=order.id,
        detail={"confirmation_id": conf.id, "total_paise": pricing.total_paise},
    )
    session.flush()

    loaded = session.scalar(
        select(Order)
        .where(Order.id == order.id)
        .options(selectinload(Order.items), selectinload(Order.events))
    )
    assert loaded is not None
    order_out = _to_order_out(loaded)

    if idempotency_key:
        session.add(
            IdempotencyKey(
                user_id=user.id,
                operation="place_order",
                key=idempotency_key,
                request_hash=req_hash,
                status_code=201,
                response_json=order_out.model_dump(mode="json"),
                expires_at=now + timedelta(hours=24),
            )
        )

    session.commit()
    return order_out


def list_orders(session: Session, user: User) -> list[OrderOut]:
    order_ids = list(
        session.scalars(
            select(Order.id).where(Order.user_id == user.id).order_by(Order.placed_at.desc())
        ).all()
    )
    for oid in order_ids:
        advance_order_lifecycle(session, oid)
    session.commit()

    orders = list(
        session.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .options(selectinload(Order.items), selectinload(Order.events))
            .order_by(Order.placed_at.desc())
        ).all()
    )
    return [_to_order_out(o) for o in orders]


def track_order(session: Session, user: User, *, order_id: str) -> OrderOut:
    order = session.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise AppError(status_code=404, code="ORDER_NOT_FOUND", message="Order not found.")

    advance_order_lifecycle(session, order_id)
    session.commit()

    loaded = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
    )
    assert loaded is not None
    return _to_order_out(loaded)


def cancel_order(
    session: Session, user: User, *, order_id: str, reason: str | None = None
) -> OrderOut:
    locked = session.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update()
    )
    if locked is None:
        raise AppError(status_code=404, code="ORDER_NOT_FOUND", message="Order not found.")

    advance_order_lifecycle(session, order_id)

    if locked.status not in CANCELLABLE_STATUSES:
        raise AppError(
            status_code=409,
            code="CANCELLATION_NOT_ALLOWED",
            message=f"Order in status '{locked.status}' cannot be cancelled.",
            detail={"current_status": locked.status, "cancellable_statuses": sorted(CANCELLABLE_STATUSES)},
        )

    now = datetime.now(UTC)
    prev_status = locked.status
    locked.status = "CANCELLED"
    locked.status_updated_at = now
    locked.cancellation_reason = reason or "Cancelled by user"

    session.execute(
        pg_insert(OrderEvent)
        .values(
            order_id=locked.id,
            from_status=prev_status,
            to_status="CANCELLED",
            actor="user",
            note=locked.cancellation_reason,
            created_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_order_events_order_status")
    )
    UserRepository(session).write_audit_log(
        user_id=user.id,
        action="ORDER_CANCELLED",
        channel="commerce",
        outcome="ALLOW",
        resource_type="order",
        resource_id=locked.id,
        detail={"from_status": prev_status},
    )
    session.commit()

    loaded = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user.id)
        .options(selectinload(Order.items), selectinload(Order.events))
    )
    assert loaded is not None
    return _to_order_out(loaded)
