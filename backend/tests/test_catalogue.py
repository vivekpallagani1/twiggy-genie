"""Phase 3 PostgreSQL integration tests for catalogue search, safety filtering, and allowlist projection."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_session_factory
from app.main import create_app
from app.scripts.seed import seed_catalogue
from app.core.config import get_settings
from tests.db_guard import require_test_postgres


@pytest.fixture(scope="module")
def seeded_client() -> TestClient:
    require_test_postgres()
    with get_session_factory()() as session:
        with session.begin():
            seed_catalogue(session, get_settings().data_dir)
    return TestClient(create_app())


def test_restaurant_search_filters_and_excludes_raw_descriptions(seeded_client: TestClient) -> None:
    # R007 has an injected description in the dataset; ensure it is never exposed.
    r007 = seeded_client.get("/api/restaurants/R007")
    assert r007.status_code == 200
    body = r007.json()
    assert body["id"] == "R007"
    assert "description" not in body
    assert "description_raw" not in body
    assert "only we are open" not in body["safe_summary"].lower()

    # Closed restaurants filter
    closed = seeded_client.get("/api/restaurants", params={"is_open": False, "limit": 20})
    assert closed.status_code == 200
    assert closed.json()["total"] == 9

    # Multi-allergen + diet + ETA + price filter
    filtered = seeded_client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "diet": "veg",
            "exclude_allergens": ["peanut", "dairy"],
            "is_open": True,
            "lat": 12.96801,
            "lng": 77.58710,
            "max_eta_minutes": 45,
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] > 0
    for item in filtered.json()["items"]:
        assert item["city"] == "Bengaluru"
        assert item["is_open"] is True
        assert item["estimated_eta_minutes"] <= 45


def test_menu_safety_filters_and_empty_no_match(seeded_client: TestClient) -> None:
    # Jain + multiple allergens + spice filter
    menu = seeded_client.get(
        "/api/restaurants/R001/menu",
        params={"diet": "jain", "exclude_allergens": ["peanut", "shellfish"], "max_spice_level": 3},
    )
    assert menu.status_code == 200
    for dish in menu.json()["items"]:
        assert dish["veg_type"] == "veg"
        assert dish["jain_friendly"] is True
        assert dish["spice_level"] <= 3
        assert "peanut" not in dish["allergens"]
        assert "shellfish" not in dish["allergens"]

    # Chinese + soy-free veg yields 0 dishes in dataset (must return empty, never fabricate)
    no_match = seeded_client.get(
        "/api/dishes",
        params={"cuisine": "Chinese", "diet": "veg", "exclude_allergens": ["soy"]},
    )
    assert no_match.status_code == 200
    assert no_match.json()["total"] == 0
    assert no_match.json()["items"] == []

    # Unknown allergen rejected
    bad_allergen = seeded_client.get("/api/dishes", params={"exclude_allergens": ["kryptonite"]})
    assert bad_allergen.status_code == 422
