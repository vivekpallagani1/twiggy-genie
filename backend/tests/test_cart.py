"""Phase 3 PostgreSQL integration tests for cart mutations, guardrails, and concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.rate_limit import auth_rate_limiter
from app.db.session import get_session_factory
from app.main import create_app
from app.models.catalogue import Dish, Restaurant
from app.scripts.seed import seed_catalogue
from tests.db_guard import require_test_postgres


@pytest.fixture(autouse=True)
def _reset_rl() -> None:
    auth_rate_limiter.reset()


@pytest.fixture(scope="module")
def seeded_client() -> TestClient:
    require_test_postgres()
    with get_session_factory()() as session:
        with session.begin():
            seed_catalogue(session, get_settings().data_dir)
    return TestClient(create_app())


def _create_user_with_address(
    client: TestClient, *, diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru"
) -> tuple[dict[str, str], str]:
    email = f"cart-{uuid4().hex[:10]}@example.com"
    pw = "StrongPassword!123"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
        },
    )
    assert reg.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    addr = client.post(
        "/api/addresses",
        headers=headers,
        json={"label": "Home", "address_line": "10 MG Road", "city": city, "is_default": True},
    )
    assert addr.status_code == 201
    return headers, addr.json()["id"]


def _find_dish_id(
    *,
    city: str = "Bengaluru",
    is_open: bool = True,
    veg_type: str = "veg",
    has_allergen: str | None = None,
    exclude_allergens: list[str] | None = None,
    exclude_restaurant_id: str | None = None,
) -> tuple[str, str, int]:
    with get_session_factory()() as session:
        stmt = (
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.city == city, Restaurant.is_open.is_(is_open), Dish.veg_type == veg_type)
        )
        if exclude_restaurant_id:
            stmt = stmt.where(Restaurant.id != exclude_restaurant_id)
        for d in session.scalars(stmt).all():
            d_all = set(d.allergens or [])
            if has_allergen and has_allergen not in d_all:
                continue
            if exclude_allergens and d_all.intersection(exclude_allergens):
                continue
            return d.id, d.restaurant_id, d.price_paise
    raise AssertionError("No matching dish found in seeded dataset")


def test_cart_crud_guardrails_conflict_and_version_bump(seeded_client: TestClient) -> None:
    headers, _addr_id = _create_user_with_address(seeded_client, diet="veg", allergens=["peanut"])
    headers_b, addr_b = _create_user_with_address(seeded_client, diet="veg", allergens=[])

    safe_dish, rest_id, unit_paise = _find_dish_id(veg_type="veg", exclude_allergens=["peanut"])
    other_rest_dish, _, _ = _find_dish_id(veg_type="veg", exclude_allergens=["peanut"], exclude_restaurant_id=rest_id)
    nonveg_dish, _, _ = _find_dish_id(veg_type="nonveg")
    peanut_dish, _, _ = _find_dish_id(veg_type="veg", has_allergen="peanut")
    closed_dish, _, _ = _find_dish_id(is_open=False, veg_type="veg")

    # Closed restaurant blocked
    assert (
        seeded_client.post("/api/cart/items", headers=headers, json={"dish_id": closed_dish, "quantity": 1}).status_code
        == 422
    )
    # Diet violation blocked
    assert (
        seeded_client.post("/api/cart/items", headers=headers, json={"dish_id": nonveg_dish, "quantity": 1}).status_code
        == 422
    )
    # Allergen violation blocked
    assert (
        seeded_client.post("/api/cart/items", headers=headers, json={"dish_id": peanut_dish, "quantity": 1}).status_code
        == 422
    )
    # Cross-user address rejected
    assert (
        seeded_client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": safe_dish, "quantity": 1, "address_id": addr_b},
        ).status_code
        == 404
    )
    # Invalid quantity rejected
    assert (
        seeded_client.post("/api/cart/items", headers=headers, json={"dish_id": safe_dish, "quantity": 99}).status_code
        == 422
    )

    # Add valid safe dish with explicit budget constraint
    add = seeded_client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": safe_dish,
            "quantity": 1,
            "constraints": {"max_total_paise": unit_paise * 2},
        },
    )
    assert add.status_code == 201
    cart = add.json()
    assert cart["version"] == 1
    assert cart["total_paise"] == unit_paise
    item_id = cart["items"][0]["id"]

    # Mixed restaurant conflict (409) leaves cart untouched
    conflict = seeded_client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": other_rest_dish, "quantity": 1},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CART_RESTAURANT_CONFLICT"

    # Explicit budget exceeded on quantity update (qty=3 > 2*unit_paise) leaves cart untouched
    over_budget = seeded_client.patch(
        f"/api/cart/items/{item_id}",
        headers=headers,
        json={"quantity": 3},
    )
    assert over_budget.status_code == 422
    assert over_budget.json()["error"]["code"] == "BUDGET_EXCEEDED"

    # Valid update increments version
    upd = seeded_client.patch(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2})
    assert upd.status_code == 200
    assert upd.json()["version"] == 2
    assert upd.json()["total_paise"] == unit_paise * 2

    # User B cannot mutate User A's cart item
    assert (
        seeded_client.patch(f"/api/cart/items/{item_id}", headers=headers_b, json={"quantity": 1}).status_code
        == 404
    )

    # Preview then remove item invalidates pending confirmation
    prev = seeded_client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    rem = seeded_client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert rem.status_code == 200
    assert rem.json()["items"] == []

    # Approve invalidated confirmation fails
    assert (
        seeded_client.post(f"/api/orders/confirmations/{conf_id}/approve", headers=headers).status_code
        == 409
    )

    # Clear cart
    assert seeded_client.delete("/api/cart", headers=headers).status_code == 200
    assert seeded_client.get("/api/cart", headers=headers).json()["status"] == "EMPTY"


def test_concurrent_cart_mutations_preserve_integrity(seeded_client: TestClient) -> None:
    headers, _ = _create_user_with_address(seeded_client, diet="nonveg")
    safe_dish, _, _ = _find_dish_id(veg_type="veg")

    def _add_once():
        return seeded_client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": safe_dish, "quantity": 1},
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(lambda _: _add_once(), range(4)))

    assert all(s == 201 for s in statuses)
    cart = seeded_client.get("/api/cart", headers=headers).json()
    assert cart["items"][0]["quantity"] == 4
