"""Shared cart service enforcing deterministic guardrails, authoritative pricing, and ETA."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.guardrails.safety import (
    check_allergen_compatibility,
    check_diet_compatibility,
    check_explicit_budget,
    check_restaurant_open,
    check_spice_bounds,
    requires_high_value_confirmation,
)
from app.models.cart import Cart, CartItem
from app.models.catalogue import Dish, Restaurant
from app.models.user import Address, User
from app.repositories.address_repo import AddressRepository
from app.repositories.cart_repo import CartRepository
from app.repositories.user_repo import UserRepository
from app.schemas.cart import CartConstraintsIn, CartItemOut, CartOut
from app.services.eta_service import estimate_delivery_eta
from app.services.pricing_service import calculate_pricing


_DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def _merge_constraints(existing: dict[str, Any], incoming: CartConstraintsIn | None) -> dict[str, Any]:
    """Merge request constraints monotonically so established hard limits cannot be silently relaxed."""
    merged = dict(existing or {})
    if incoming is None:
        return merged

    if incoming.max_total_paise is not None:
        prev_budget = merged.get("max_total_paise")
        if prev_budget is not None and incoming.max_total_paise > int(prev_budget):
            raise AppError(
                status_code=422,
                code="CONSTRAINT_RELAXATION_FORBIDDEN",
                message="Existing explicit budget constraint cannot be relaxed.",
                detail={"existing_max_total_paise": prev_budget, "requested": incoming.max_total_paise},
            )
        merged["max_total_paise"] = incoming.max_total_paise

    if incoming.max_eta_minutes is not None:
        prev_eta = merged.get("max_eta_minutes")
        if prev_eta is not None and incoming.max_eta_minutes > int(prev_eta):
            raise AppError(
                status_code=422,
                code="CONSTRAINT_RELAXATION_FORBIDDEN",
                message="Existing explicit ETA constraint cannot be relaxed.",
                detail={"existing_max_eta_minutes": prev_eta, "requested": incoming.max_eta_minutes},
            )
        merged["max_eta_minutes"] = incoming.max_eta_minutes

    if incoming.requested_diet is not None:
        prev_diet = merged.get("requested_diet")
        if prev_diet is not None and _DIET_STRICTNESS[incoming.requested_diet] < _DIET_STRICTNESS[prev_diet]:
            raise AppError(
                status_code=422,
                code="CONSTRAINT_RELAXATION_FORBIDDEN",
                message="Existing dietary constraint cannot be weakened.",
                detail={"existing_diet": prev_diet, "requested": incoming.requested_diet},
            )
        merged["requested_diet"] = incoming.requested_diet

    if incoming.extra_allergens:
        prev = list(merged.get("extra_allergens") or [])
        merged["extra_allergens"] = list(dict.fromkeys([*prev, *incoming.extra_allergens]))

    if incoming.min_spice_level is not None:
        prev_min = merged.get("min_spice_level")
        if prev_min is not None and incoming.min_spice_level < int(prev_min):
            raise AppError(
                status_code=422,
                code="CONSTRAINT_RELAXATION_FORBIDDEN",
                message="Existing minimum spice constraint cannot be lowered.",
            )
        merged["min_spice_level"] = incoming.min_spice_level

    if incoming.max_spice_level is not None:
        prev_max = merged.get("max_spice_level")
        if prev_max is not None and incoming.max_spice_level > int(prev_max):
            raise AppError(
                status_code=422,
                code="CONSTRAINT_RELAXATION_FORBIDDEN",
                message="Existing maximum spice constraint cannot be raised.",
            )
        merged["max_spice_level"] = incoming.max_spice_level

    if (
        merged.get("min_spice_level") is not None
        and merged.get("max_spice_level") is not None
        and int(merged["min_spice_level"]) > int(merged["max_spice_level"])
    ):
        raise AppError(
            status_code=422,
            code="SPICE_CONSTRAINT_VIOLATION",
            message="min_spice_level cannot exceed max_spice_level.",
        )

    if incoming.food_requirements is not None:
        merged["food_requirements"] = incoming.food_requirements
    return merged


def _resolve_cart_address(
    session: Session, user: User, requested_address_id: UUID | None, cart_address_id: UUID | None
) -> Address | None:
    addr_repo = AddressRepository(session)
    target_id = requested_address_id or cart_address_id
    if target_id is not None:
        addr = addr_repo.get_active_by_id_for_user(target_id, user.id)
        if addr is None:
            raise AppError(
                status_code=404,
                code="ADDRESS_NOT_FOUND",
                message="Selected delivery address not found.",
            )
        return addr
    return addr_repo.get_default_active_for_user(user.id)


def _validate_cart_items_and_build_snapshot(
    session: Session,
    *,
    user: User,
    cart: Cart,
    restaurant: Restaurant,
    address: Address | None,
    projected_lines: list[tuple[Dish, int]],
    constraints: dict[str, Any],
) -> tuple[Any, Any]:
    """Validate all items against guardrails and compute authoritative pricing + ETA."""
    check_restaurant_open(is_open=restaurant.is_open, restaurant_name=restaurant.name)

    requested_diet = constraints.get("requested_diet")
    extra_allergens = constraints.get("extra_allergens") or []
    min_spice = constraints.get("min_spice_level")
    max_spice = constraints.get("max_spice_level")

    pricing_inputs: list[tuple[str, int, int]] = []
    prep_minutes_list: list[int] = []
    total_qty = 0

    for dish, qty in projected_lines:
        if qty < 1 or qty > 50:
            raise AppError(
                status_code=422,
                code="INVALID_QUANTITY",
                message=f"Quantity for '{dish.name}' must be between 1 and 50.",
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
        pricing_inputs.append((dish.id, qty, dish.price_paise))
        prep_minutes_list.append(dish.prep_minutes)
        total_qty += qty

    pricing = calculate_pricing(pricing_inputs)
    check_explicit_budget(
        max_total_paise=constraints.get("max_total_paise"),
        projected_total_paise=pricing.total_paise,
    )

    eta = None
    if address is not None and projected_lines:
        eta = estimate_delivery_eta(
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            restaurant_city=restaurant.city,
            address_lat=address.lat,
            address_lng=address.lng,
            address_city=address.city,
            item_prep_minutes=prep_minutes_list,
            total_qty=total_qty,
        )
        max_eta = constraints.get("max_eta_minutes")
        if max_eta is not None and eta.eta_minutes > max_eta:
            raise AppError(
                status_code=422,
                code="ETA_EXCEEDED",
                message=f"Estimated delivery time ({eta.eta_minutes} min) exceeds max ({max_eta} min).",
                detail={"eta_minutes": eta.eta_minutes, "max_eta_minutes": max_eta},
            )

    return pricing, eta


def build_cart_out(session: Session, user: User, cart: Cart | None) -> CartOut:
    if cart is None or not cart.items:
        return CartOut(
            id=cart.id if cart else None,
            user_id=user.id,
            restaurant_id=cart.restaurant_id if cart else None,
            address_id=cart.address_id if cart else None,
            status=cart.status if cart else "EMPTY",
            version=cart.version if cart else 0,
            constraints=dict(cart.constraints_json or {}) if cart else {},
            updated_at=cart.updated_at if cart else None,
        )

    settings = get_settings()
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    address = (
        AddressRepository(session).get_active_by_id_for_user(cart.address_id, user.id)
        if cart.address_id
        else AddressRepository(session).get_default_active_for_user(user.id)
    )

    dish_map: dict[str, Dish] = {}
    pricing_inputs: list[tuple[str, int, int]] = []
    prep_list: list[int] = []
    total_qty = 0
    for item in cart.items:
        dish = session.get(Dish, item.dish_id)
        if dish is not None:
            dish_map[item.dish_id] = dish
            pricing_inputs.append((dish.id, item.quantity, dish.price_paise))
            prep_list.append(dish.prep_minutes)
            total_qty += item.quantity

    pricing = calculate_pricing(pricing_inputs, settings=settings)
    eta = None
    if restaurant is not None and address is not None and prep_list:
        try:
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
        except AppError:
            eta = None

    items_out: list[CartItemOut] = []
    for item in sorted(cart.items, key=lambda i: i.created_at):
        dish = dish_map[item.dish_id]
        line_total = dish.price_paise * item.quantity
        items_out.append(
            CartItemOut(
                id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens or []),
                quantity=item.quantity,
                unit_price_paise=dish.price_paise,
                unit_price_rupees=dish.price_paise // 100,
                line_total_paise=line_total,
                line_total_rupees=line_total // 100,
                prep_minutes=dish.prep_minutes,
            )
        )

    return CartOut(
        id=cart.id,
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        address_id=address.id if address else cart.address_id,
        status=cart.status,
        version=cart.version,
        items=items_out,
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        tax_paise=pricing.tax_paise,
        discount_paise=pricing.discount_paise,
        total_paise=pricing.total_paise,
        total_rupees=pricing.total_paise // 100,
        eta_minutes=eta.eta_minutes if eta else None,
        distance_km=float(eta.distance_km) if eta else None,
        requires_high_value_confirm=requires_high_value_confirmation(
            total_paise=pricing.total_paise,
            threshold_paise=settings.high_value_threshold_paise,
        ),
        constraints=dict(cart.constraints_json or {}),
        updated_at=cart.updated_at,
    )


def view_cart(session: Session, user: User) -> CartOut:
    cart = CartRepository(session).get_active_cart(user.id)
    return build_cart_out(session, user, cart)


def add_to_cart(
    session: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    address_id: UUID | None = None,
    constraints: CartConstraintsIn | None = None,
) -> CartOut:
    if quantity < 1 or quantity > 50:
        raise AppError(
            status_code=422,
            code="INVALID_QUANTITY",
            message="Quantity must be between 1 and 50.",
        )

    user_repo = UserRepository(session)
    locked_user = user_repo.get_by_id_for_update(user.id)
    if locked_user is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")
    user = locked_user

    dish = session.get(Dish, dish_id)
    if dish is None:
        raise AppError(status_code=404, code="DISH_NOT_FOUND", message=f"Dish '{dish_id}' not found.")
    restaurant = session.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise AppError(status_code=404, code="RESTAURANT_NOT_FOUND", message="Restaurant not found.")

    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)

    if (
        cart is not None
        and cart.items
        and cart.restaurant_id is not None
        and cart.restaurant_id != restaurant.id
    ):
        raise AppError(
            status_code=409,
            code="CART_RESTAURANT_CONFLICT",
            message=(
                f"Your active cart contains items from '{cart.restaurant_id}'. "
                "Clear your cart before ordering from a different restaurant."
            ),
            detail={
                "current_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": restaurant.id,
            },
        )

    resolved_address = _resolve_cart_address(
        session, user, address_id, cart.address_id if cart else None
    )
    merged_constraints = _merge_constraints(
        cart.constraints_json if cart else {}, constraints
    )

    # Build projected lines to validate everything BEFORE mutating cart state.
    projected_lines: list[tuple[Dish, int]] = []
    existing_qty = 0
    if cart is not None:
        for item in cart.items:
            if item.dish_id == dish.id:
                existing_qty = item.quantity
            else:
                d = session.get(Dish, item.dish_id)
                if d is not None:
                    projected_lines.append((d, item.quantity))
    new_qty = existing_qty + quantity
    projected_lines.append((dish, new_qty))

    if cart is None:
        temp_cart = Cart(
            user_id=user.id,
            restaurant_id=restaurant.id,
            address_id=resolved_address.id if resolved_address else None,
            constraints_json=merged_constraints,
        )
    else:
        temp_cart = cart

    _validate_cart_items_and_build_snapshot(
        session,
        user=user,
        cart=temp_cart,
        restaurant=restaurant,
        address=resolved_address,
        projected_lines=projected_lines,
        constraints=merged_constraints,
    )

    if cart is None:
        cart = cart_repo.create_active_cart(
            user_id=user.id,
            restaurant_id=restaurant.id,
            address_id=resolved_address.id if resolved_address else None,
            constraints_json=merged_constraints,
        )
    else:
        cart.restaurant_id = restaurant.id
        cart.address_id = resolved_address.id if resolved_address else cart.address_id
        cart.constraints_json = merged_constraints
        cart.version += 1

    existing_item = cart_repo.get_item_by_dish(cart.id, dish.id)
    if existing_item is not None:
        existing_item.quantity = new_qty
        existing_item.unit_price_paise = dish.price_paise
    else:
        session.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=new_qty,
                unit_price_paise=dish.price_paise,
            )
        )

    cart_repo.invalidate_pending_confirmations_for_cart(cart.id)
    session.commit()
    session.refresh(cart)
    return build_cart_out(session, user, cart_repo.get_active_cart(user.id))


def update_cart_item(
    session: Session,
    user: User,
    *,
    item_id: UUID,
    quantity: int,
) -> CartOut:
    if quantity < 1 or quantity > 50:
        raise AppError(status_code=422, code="INVALID_QUANTITY", message="Quantity must be between 1 and 50.")

    UserRepository(session).get_by_id_for_update(user.id)
    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)
    if cart is None or not cart.items:
        raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Cart item not found.")

    target = cart_repo.get_item_by_id(cart.id, item_id)
    if target is None:
        raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Cart item not found.")

    restaurant = session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise AppError(status_code=404, code="RESTAURANT_NOT_FOUND", message="Restaurant not found.")

    address = _resolve_cart_address(session, user, None, cart.address_id)
    projected_lines: list[tuple[Dish, int]] = []
    for item in cart.items:
        d = session.get(Dish, item.dish_id)
        if d is not None:
            projected_lines.append((d, quantity if item.id == target.id else item.quantity))

    _validate_cart_items_and_build_snapshot(
        session,
        user=user,
        cart=cart,
        restaurant=restaurant,
        address=address,
        projected_lines=projected_lines,
        constraints=dict(cart.constraints_json or {}),
    )

    target_dish = session.get(Dish, target.dish_id)
    target.quantity = quantity
    if target_dish is not None:
        target.unit_price_paise = target_dish.price_paise
    cart.version += 1
    cart_repo.invalidate_pending_confirmations_for_cart(cart.id)
    session.commit()
    return build_cart_out(session, user, cart_repo.get_active_cart(user.id))


def remove_from_cart(session: Session, user: User, *, item_id: UUID) -> CartOut:
    UserRepository(session).get_by_id_for_update(user.id)
    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)
    if cart is None:
        raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Cart item not found.")

    target = cart_repo.get_item_by_id(cart.id, item_id)
    if target is None:
        raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Cart item not found.")

    session.delete(target)
    session.flush()
    remaining = [i for i in cart.items if i.id != item_id]
    if not remaining:
        cart.restaurant_id = None
    cart.version += 1
    cart_repo.invalidate_pending_confirmations_for_cart(cart.id)
    session.commit()
    session.expire(cart)
    return build_cart_out(session, user, cart_repo.get_active_cart(user.id))


def clear_cart(session: Session, user: User) -> CartOut:
    UserRepository(session).get_by_id_for_update(user.id)
    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)
    if cart is not None:
        cart_repo.invalidate_pending_confirmations_for_cart(cart.id)
        cart.status = "CLEARED"
        cart.version += 1
        session.commit()
    return CartOut(user_id=user.id, status="EMPTY")


def reset_cart_constraints(session: Session, user: User) -> CartOut:
    """Trusted user:web-only action to explicitly reset active cart request constraints."""
    UserRepository(session).get_by_id_for_update(user.id)
    cart_repo = CartRepository(session)
    cart = cart_repo.get_active_cart_for_update(user.id)
    if cart is not None:
        cart.constraints_json = {}
        cart.version += 1
        cart_repo.invalidate_pending_confirmations_for_cart(cart.id)
        session.commit()
    return build_cart_out(session, user, cart_repo.get_active_cart(user.id))
