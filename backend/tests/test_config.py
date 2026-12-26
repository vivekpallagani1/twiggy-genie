import unittest

from pydantic import ValidationError

from app.core.config import (
    MANDATORY_HIGH_VALUE_THRESHOLD_PAISE,
    Settings,
    escape_alembic_url,
)


class TestConfigValidation(unittest.TestCase):
    def test_defaults_use_zero_simulation_fees_and_postgresql(self) -> None:
        settings = Settings()
        self.assertEqual(settings.default_delivery_fee_paise, 0)
        self.assertEqual(settings.default_tax_paise, 0)
        self.assertEqual(settings.high_value_threshold_paise, MANDATORY_HIGH_VALUE_THRESHOLD_PAISE)
        self.assertEqual(settings.db_connect_timeout_seconds, 15)
        self.assertTrue(settings.sqlalchemy_database_url.startswith("postgresql+psycopg://"))

    def test_bare_postgresql_url_upgrades_to_psycopg_driver(self) -> None:
        settings = Settings(database_url="postgresql://user:pass@localhost:5432/db")
        self.assertEqual(
            settings.sqlalchemy_database_url, "postgresql+psycopg://user:pass@localhost:5432/db"
        )

    def test_sqlite_url_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(database_url="sqlite:///./local.db")

    def test_negative_fee_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(default_delivery_fee_paise=-1)

    def test_non_postgres_url_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(database_url="mysql://user:pass@localhost/db")

    def test_high_value_threshold_cannot_be_weakened(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(high_value_threshold_paise=200_001)
        stricter = Settings(high_value_threshold_paise=150_000)
        self.assertEqual(stricter.high_value_threshold_paise, 150_000)

    def test_production_rejects_placeholder_jwt_and_default_db_password(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(
                environment="production",
                jwt_secret_key="replace_with_32_byte_random_hex_before_phase_2",
                database_url="postgresql+psycopg://app:Str0ng%40Pass123@db.internal:5432/twiggy",
            )
        with self.assertRaises(ValidationError):
            Settings(
                environment="production",
                jwt_secret_key="a" * 48,
                database_url="postgresql+psycopg://twiggy:change_me_local_only@db.internal:5432/twiggy",
            )
        with self.assertRaises(ValidationError):
            Settings(
                environment="staging",
                jwt_secret_key="too-short-secret",
                database_url="postgresql+psycopg://app:Str0ng%40Pass123@db.internal:5432/twiggy",
            )

    def test_production_accepts_strong_jwt_and_percent_encoded_password(self) -> None:
        raw_url = "postgresql+psycopg://app:Str0ng%40Pass%2F25@db.internal:5432/twiggy"
        settings = Settings(
            environment="production",
            jwt_secret_key="x" * 48,
            database_url=raw_url,
            llm_provider="gemini",
        )
        self.assertEqual(settings.sqlalchemy_database_url, raw_url)
        self.assertEqual(
            escape_alembic_url(raw_url),
            "postgresql+psycopg://app:Str0ng%%40Pass%%2F25@db.internal:5432/twiggy",
        )

    def test_db_connect_timeout_bounds(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(db_connect_timeout_seconds=0)
        with self.assertRaises(ValidationError):
            Settings(db_connect_timeout_seconds=120)

    def test_rate_limit_ignores_untrusted_x_forwarded_for(self) -> None:
        from starlette.requests import Request
        from app.core.config import get_settings
        from app.core.errors import AppError
        from app.core.rate_limit import auth_rate_limiter, enforce_auth_rate_limit

        auth_rate_limiter.reset()
        settings = get_settings()
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/auth/login",
            "client": ("198.51.100.10", 12345),
            "headers": [(b"x-forwarded-for", b"203.0.113.1")],
        }
        req1 = Request(scope)
        for i in range(settings.auth_rate_limit_max_attempts):
            # Spoofing a different X-Forwarded-For per request must NOT bypass the limit
            req = Request({**scope, "headers": [(b"x-forwarded-for", f"203.0.113.{i}".encode())]})
            enforce_auth_rate_limit(req, bucket="test:spoof")
        with self.assertRaises(AppError) as ctx:
            enforce_auth_rate_limit(req1, bucket="test:spoof")
        self.assertEqual(ctx.exception.status_code, 429)
        auth_rate_limiter.reset()

    def test_eval_token_rate_limit_allows_normal_eval_and_blocks_excess(self) -> None:
        from starlette.requests import Request
        from app.core.config import get_settings
        from app.core.errors import AppError
        from app.core.rate_limit import auth_rate_limiter, enforce_eval_rate_limit

        auth_rate_limiter.reset()
        settings = get_settings()
        # Must comfortably allow a 40-intent evaluation run without throttling
        self.assertGreaterEqual(settings.eval_rate_limit_max_attempts, 40)
        req = Request({
            "type": "http",
            "method": "POST",
            "path": "/api/eval/token",
            "client": ("198.51.100.42", 12345),
            "headers": [],
        })
        for _ in range(settings.eval_rate_limit_max_attempts):
            enforce_eval_rate_limit(req)
        with self.assertRaises(AppError) as ctx:
            enforce_eval_rate_limit(req)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIn("Retry-After", ctx.exception.headers or {})
        auth_rate_limiter.reset()


if __name__ == "__main__":
    unittest.main()
