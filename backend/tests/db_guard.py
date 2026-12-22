"""Shared PostgreSQL integration test guard enforcing dedicated test DB isolation."""

from __future__ import annotations

import os

import pytest
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.session import check_database_connection


def strict_postgres_required() -> bool:
    return os.getenv("TWIGGY_REQUIRE_POSTGRES", "").strip().lower() in {"1", "true", "yes"}


def require_test_postgres() -> None:
    """Ensure mutating DB tests run only against a reachable, dedicated '*_test' database."""
    settings = get_settings()
    if settings.environment in {"staging", "production"}:
        pytest.fail(
            f"Refusing to run mutating database integration tests against {settings.environment}."
        )
    db_name = (make_url(settings.sqlalchemy_database_url).database or "").strip()
    if not db_name or db_name == "twiggy_genie" or not db_name.endswith("_test"):
        pytest.fail(
            f"Refusing to run mutating database integration tests against non-test database {db_name!r}. "
            "Configure DATABASE_URL to a dedicated '*_test' database (e.g. 'twiggy_genie_test')."
        )
    ok, err = check_database_connection()
    if not ok:
        message = f"PostgreSQL 16 unavailable ({err}); refusing SQLite fallback."
        if strict_postgres_required():
            pytest.fail(message)
        pytest.skip(message)
