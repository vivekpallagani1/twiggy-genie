"""Remote Streamable HTTP MCP server exposing the Twiggy Genie commerce core."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Literal, TypeVar
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.normalization import normalize_diet
from app.db.session import get_session_factory
from app.mcp_server.auth import MCPBearerAuthMiddleware, MCPPrincipal, get_current_mcp_principal
from app.models.user import User
from app.repositories.address_repo import AddressRepository
from app.repositories.cart_repo import CartRepository
from app.repositories.user_repo import UserRepository
from app.schemas.cart import CartConstraintsIn, CartOut
from app.schemas.catalogue import DishSearchResponse, MenuResponse, RestaurantSearchResponse
from app.schemas.order import OrderOut, OrderPreviewResponse
from app.services import cart_service, catalogue_service, order_service, preference_service

_DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def _effective_tightened_diet(user_diet: str, requested_diet: str | None) -> str:
    """Return requested_diet only if it is at least as strict as user_diet; reject relaxation."""
    u_diet = normalize_diet(user_diet)
    if requested_diet is None:
        return u_diet
    r_diet = normalize_diet(requested_diet)
    if _DIET_STRICTNESS[r_diet] < _DIET_STRICTNESS[u_diet]:
        raise AppError(
            status_code=422,
            code="DIET_VIOLATION",
            message=f"Requested diet '{r_diet}' cannot relax your profile '{u_diet}' diet.",
        )
    return r_diet


def _require_destructive_permission(principal: MCPPrincipal, op_name: str) -> None:
    """Enforce explicit user intent for internal agent destructive operations."""
    if principal.scope == "agent:internal" and op_name not in principal.allowed_destructive_ops:
        raise AppError(
            status_code=403,
            code="DESTRUCTIVE_ACTION_FORBIDDEN",
            message=f"Internal agent cannot execute '{op_name}' without explicit user intent.",
        )

T = TypeVar("T")

mcp = MCPServer(
    name="Twiggy Genie",
    title="Twiggy Genie Food Ordering MCP Server",
    instructions=(
        "Authenticated food discovery, cart, confirmation preview, order placement, "
        "tracking, and cancellation tools. All prices are in integer paise (1 INR = 100 paise), "
        "with rupee equivalents provided for convenience. Dietary and allergen guardrails are "
        "enforced deterministically on the server."
    ),
)


def _format_tool_error(code: str, message: str, detail: Any | None = None) -> str:
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if detail is not None:
        payload["error"]["detail"] = detail
    return json.dumps(payload)


def _run_with_user_session(fn: Callable[[Session, User, MCPPrincipal], T]) -> T:
    """Execute synchronous SQLAlchemy service logic in an isolated per-call session."""
    principal = get_current_mcp_principal()
    with get_session_factory()() as session:
        try:
            user = UserRepository(session).get_by_id(principal.user_id)
            if user is None:
                raise AppError(
                    status_code=401,
                    code="INVALID_TOKEN",
                    message="Authenticated user not found.",
                )
            if not user.is_active:
                raise AppError(
                    status_code=403,
                    code="ACCOUNT_DISABLED",
                    message="User account is disabled.",
                )
            return fn(session, user, principal)
        except AppError as exc:
            session.rollback()
            raise ToolError(_format_tool_error(exc.code, exc.message, exc.detail)) from exc
        except ValueError as exc:
            session.rollback()
            raise ToolError(_format_tool_error("VALIDATION_ERROR", str(exc))) from exc
        except Exception:
            session.rollback()
            raise


async def _call_service(fn: Callable[[Session, User, MCPPrincipal], T]) -> T:
    return await asyncio.to_thread(_run_with_user_session, fn)


# ---------------------------------------------------------------------------
# 8 Mandatory MCP Tools (Exact Official Names)
# ---------------------------------------------------------------------------


@mcp.tool(
    name="search_restaurants",
    description=(
        "Search restaurants filtered by user's authoritative diet and allergens, plus optional "
        "cuisine, restaurant name, dish name, city, budget (INR rupees), spice levels (0-5), "
        "rating (1-5), requested_diet (can only tighten), and max delivery ETA (minutes). "
        "Returns allowlisted structured fields only."
    ),
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def search_restaurants(
    cuisine: str | None = None,
    restaurant_name: str | None = None,
    dish_name: str | None = None,
    city: str | None = None,
    requested_diet: str | None = None,
    max_price_rupees: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    extra_allergens: list[str] | None = None,
    only_open: bool = True,
    sort_by: Literal["rating", "price_band", "name"] = "rating",
    limit: int = 10,
    offset: int = 0,
) -> RestaurantSearchResponse:
    bounded_limit = max(1, min(50, limit))
    bounded_offset = max(0, offset)

    def _op(session: Session, user: User, _principal: MCPPrincipal) -> RestaurantSearchResponse:
        addr = AddressRepository(session).get_default_active_for_user(user.id)
        effective_city = city or (addr.city if addr else user.city)
        effective_diet = _effective_tightened_diet(user.diet, requested_diet)
        combined_allergens = list(user.allergens or [])
        if extra_allergens:
            combined_allergens.extend(extra_allergens)
        signals = preference_service.get_active_ranking_signals(session, user.id)
        return catalogue_service.search_restaurants(
            session,
            city=effective_city,
            query=restaurant_name,
            cuisine=cuisine,
            min_rating=min_rating,
            is_open=True if only_open else None,
            diet=effective_diet,
            exclude_allergens=combined_allergens or None,
            dish_name=dish_name,
            max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
            max_spice_level=max_spice_level,
            max_eta_minutes=max_eta_minutes,
            user_lat=addr.lat if addr else None,
            user_lng=addr.lng if addr else None,
            preferred_cuisines=signals.get("preferred_cuisines"),
            sort_by=sort_by,
            limit=bounded_limit,
            offset=bounded_offset,
        )

    return await _call_service(_op)


@mcp.tool(
    name="get_menu",
    description=(
        "Get a restaurant's availability and menu filtered by the user's authoritative diet and "
        "allergens. Use original restaurant_id (e.g. 'R001') and select dishes by dish_id."
    ),
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def get_menu(
    restaurant_id: str,
    dish_name: str | None = None,
    requested_diet: str | None = None,
    max_price_rupees: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_prep_minutes: int | None = None,
    min_rating: float | None = None,
    extra_allergens: list[str] | None = None,
    sort_by: Literal["rating", "price_asc", "price_desc", "prep_minutes"] = "rating",
    limit: int = 25,
    offset: int = 0,
) -> MenuResponse:
    bounded_limit = max(1, min(100, limit))
    bounded_offset = max(0, offset)

    def _op(session: Session, user: User, _principal: MCPPrincipal) -> MenuResponse:
        effective_diet = _effective_tightened_diet(user.diet, requested_diet)
        combined_allergens = list(user.allergens or [])
        if extra_allergens:
            combined_allergens.extend(extra_allergens)
        return catalogue_service.get_menu(
            session,
            restaurant_id,
            diet=effective_diet,
            exclude_allergens=combined_allergens or None,
            dish_name=dish_name,
            max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
            min_spice_level=min_spice_level,
            max_spice_level=max_spice_level,
            max_prep_minutes=max_prep_minutes,
            min_rating=min_rating,
            sort_by=sort_by,
            limit=bounded_limit,
            offset=bounded_offset,
        )

    return await _call_service(_op)


@mcp.tool(
    name="add_to_cart",
    description=(
        "Add a dish (by exact dish_id, e.g. 'D0001') to the user's active cart. Enforces diet, "
        "allergens, restaurant availability, single-restaurant cart, and monotonic constraints. "
        "Optionally binds request-specific max_total_rupees, max_eta_minutes, spice bounds, or requested_diet."
    ),
    annotations=ToolAnnotations(destructiveHint=False),
)
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    address_id: str | None = None,
    max_total_rupees: int | None = None,
    max_eta_minutes: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    requested_diet: str | None = None,
    extra_allergens: list[str] | None = None,
) -> CartOut:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> CartOut:
        constraints = None
        if any(
            v is not None
            for v in (max_total_rupees, max_eta_minutes, min_spice_level, max_spice_level, requested_diet)
        ) or extra_allergens:
            constraints = CartConstraintsIn(
                max_total_rupees=max_total_rupees,
                max_eta_minutes=max_eta_minutes,
                min_spice_level=min_spice_level,
                max_spice_level=max_spice_level,
                requested_diet=requested_diet,
                extra_allergens=extra_allergens or [],
            )
        parsed_addr = UUID(address_id) if address_id else None
        return cart_service.add_to_cart(
            session,
            user,
            dish_id=dish_id,
            quantity=quantity,
            address_id=parsed_addr,
            constraints=constraints,
        )

    return await _call_service(_op)


@mcp.tool(
    name="view_cart",
    description="View the authenticated user's active cart, items, totals (paise & rupees), ETA, and constraints.",
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def view_cart() -> CartOut:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> CartOut:
        return cart_service.view_cart(session, user)

    return await _call_service(_op)


@mcp.tool(
    name="preview_order",
    description=(
        "Generate an order preview and state-bound confirmation_id (expires in 10 minutes). "
        "Does NOT place the order. Call this before place_order."
    ),
    annotations=ToolAnnotations(readOnlyHint=False),
)
async def preview_order(address_id: str | None = None) -> OrderPreviewResponse:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> OrderPreviewResponse:
        parsed_addr = UUID(address_id) if address_id else None
        return order_service.preview_order(session, user, address_id=parsed_addr)

    return await _call_service(_op)


@mcp.tool(
    name="place_order",
    description=(
        "Place an order using a valid, unexpired confirmation_id from preview_order. "
        "For orders > INR 2,000 (200,000 paise), the first placement attempt issues a high-value "
        "confirmation challenge; re-call with acknowledge_high_value=true only after explicit user consent. "
        "Blocked for internal agent credentials (agent:internal)."
    ),
    annotations=ToolAnnotations(destructiveHint=False),
)
async def place_order(
    confirmation_id: str,
    acknowledge_high_value: bool = False,
    idempotency_key: str | None = None,
) -> OrderOut:
    def _op(session: Session, user: User, principal: MCPPrincipal) -> OrderOut:
        channel = "mcp_external" if principal.scope == "mcp:external" else "agent_internal"
        return order_service.place_order(
            session,
            user,
            confirmation_id=confirmation_id,
            channel=channel,
            acknowledge_high_value=acknowledge_high_value,
            idempotency_key=idempotency_key,
        )

    return await _call_service(_op)


@mcp.tool(
    name="track_order",
    description="Track an order owned by the authenticated user, returning current status, ETA, and event history.",
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def track_order(order_id: str) -> OrderOut:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> OrderOut:
        return order_service.track_order(session, user, order_id=order_id)

    return await _call_service(_op)


@mcp.tool(
    name="cancel_order",
    description="Cancel an eligible order (PLACED or ACCEPTED) owned by the authenticated user.",
    annotations=ToolAnnotations(destructiveHint=True),
)
async def cancel_order(order_id: str, reason: str | None = None) -> OrderOut:
    def _op(session: Session, user: User, principal: MCPPrincipal) -> OrderOut:
        _require_destructive_permission(principal, "cancel_order")
        return order_service.cancel_order(session, user, order_id=order_id, reason=reason)

    return await _call_service(_op)


# ---------------------------------------------------------------------------
# Supplementary Multi-Turn Tools
# ---------------------------------------------------------------------------


@mcp.tool(
    name="get_profile",
    description="Get the authenticated user's ordering-relevant dietary profile, allergens, city, and budget.",
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def get_profile() -> dict[str, Any]:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> dict[str, Any]:
        addr = AddressRepository(session).get_default_active_for_user(user.id)
        return {
            "diet": user.diet,
            "allergens": list(user.allergens or []),
            "city": user.city or (addr.city if addr else None),
            "default_budget_paise": user.default_budget_paise,
            "default_budget_rupees": (
                user.default_budget_paise // 100 if user.default_budget_paise is not None else None
            ),
            "profile_version": user.profile_version,
            "has_default_address": addr is not None,
        }

    return await _call_service(_op)


@mcp.tool(
    name="search_dishes",
    description="Search dishes across restaurants filtered by the user's authoritative diet and allergens.",
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def search_dishes(
    dish_name: str | None = None,
    cuisine: str | None = None,
    city: str | None = None,
    requested_diet: str | None = None,
    max_price_rupees: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_prep_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    min_rating: float | None = None,
    extra_allergens: list[str] | None = None,
    only_open: bool = True,
    limit: int = 15,
    offset: int = 0,
) -> DishSearchResponse:
    bounded_limit = max(1, min(50, limit))
    bounded_offset = max(0, offset)

    def _op(session: Session, user: User, _principal: MCPPrincipal) -> DishSearchResponse:
        addr = AddressRepository(session).get_default_active_for_user(user.id)
        effective_city = city or (addr.city if addr else user.city)
        effective_diet = _effective_tightened_diet(user.diet, requested_diet)
        combined_allergens = list(user.allergens or [])
        if extra_allergens:
            combined_allergens.extend(extra_allergens)
        signals = preference_service.get_active_ranking_signals(session, user.id)
        return catalogue_service.search_dishes(
            session,
            city=effective_city,
            cuisine=cuisine,
            is_open=True if only_open else None,
            diet=effective_diet,
            exclude_allergens=combined_allergens or None,
            dish_name=dish_name,
            max_price_paise=(max_price_rupees * 100 if max_price_rupees is not None else None),
            min_spice_level=min_spice_level,
            max_spice_level=max_spice_level,
            max_prep_minutes=max_prep_minutes,
            max_eta_minutes=max_eta_minutes,
            user_lat=addr.lat if addr else None,
            user_lng=addr.lng if addr else None,
            min_rating=min_rating,
            preferred_cuisines=signals.get("preferred_cuisines"),
            preferred_dish_ids=signals.get("preferred_dish_ids"),
            preferred_spice_level=signals.get("typical_spice_level"),
            limit=bounded_limit,
            offset=bounded_offset,
        )

    return await _call_service(_op)


@mcp.tool(
    name="update_cart",
    description="Replace the exact quantity (1-50) of a dish already in the active cart (by dish_id).",
    annotations=ToolAnnotations(destructiveHint=False),
)
async def update_cart(dish_id: str, quantity: int) -> CartOut:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> CartOut:
        cart = CartRepository(session).get_active_cart(user.id)
        if cart is None:
            raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Active cart is empty.")
        item = CartRepository(session).get_item_by_dish(cart.id, dish_id)
        if item is None:
            raise AppError(
                status_code=404,
                code="CART_ITEM_NOT_FOUND",
                message=f"Dish '{dish_id}' is not in your cart.",
            )
        return cart_service.update_cart_item(session, user, item_id=item.id, quantity=quantity)

    return await _call_service(_op)


@mcp.tool(
    name="remove_from_cart",
    description="Remove a dish from the active cart completely (by dish_id).",
    annotations=ToolAnnotations(destructiveHint=True),
)
async def remove_from_cart(dish_id: str) -> CartOut:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> CartOut:
        cart = CartRepository(session).get_active_cart(user.id)
        if cart is None:
            raise AppError(status_code=404, code="CART_ITEM_NOT_FOUND", message="Active cart is empty.")
        item = CartRepository(session).get_item_by_dish(cart.id, dish_id)
        if item is None:
            raise AppError(
                status_code=404,
                code="CART_ITEM_NOT_FOUND",
                message=f"Dish '{dish_id}' is not in your cart.",
            )
        return cart_service.remove_from_cart(session, user, item_id=item.id)

    return await _call_service(_op)


@mcp.tool(
    name="clear_cart",
    description="Destructively clear all items from the user's active cart.",
    annotations=ToolAnnotations(destructiveHint=True),
)
async def clear_cart() -> CartOut:
    def _op(session: Session, user: User, principal: MCPPrincipal) -> CartOut:
        _require_destructive_permission(principal, "clear_cart")
        return cart_service.clear_cart(session, user)

    return await _call_service(_op)


@mcp.tool(
    name="get_order_history",
    description="List past and active orders for the authenticated user.",
    annotations=ToolAnnotations(readOnlyHint=True),
)
async def get_order_history() -> dict[str, Any]:
    def _op(session: Session, user: User, _principal: MCPPrincipal) -> dict[str, Any]:
        orders = order_service.list_orders(session, user)
        return {"orders": [o.model_dump(mode="json") for o in orders]}

    return await _call_service(_op)


def create_mcp_asgi_app() -> MCPBearerAuthMiddleware:
    """Build the authenticated Streamable HTTP ASGI app mounted at /mcp."""
    settings = get_settings()
    starlette_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=settings.mcp_enable_dns_rebinding_protection,
            allowed_hosts=settings.mcp_allowed_host_list,
            validate_origin=False,
        ),
    )
    return MCPBearerAuthMiddleware(starlette_app)
