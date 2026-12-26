import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Mandatory INR 2,000 high-value confirmation threshold (integer paise).
# Environment configuration may tighten this value, never weaken it above 200,000 paise.
MANDATORY_HIGH_VALUE_THRESHOLD_PAISE = 200_000

_UNSAFE_JWT_PLACEHOLDERS = {
    "",
    "replace_with_32_byte_random_hex_before_phase_2",
    "change_me",
    "changeme",
    "secret",
    "dev-secret",
}

_UNSAFE_DB_PASSWORDS = {
    "",
    "change_me_local_only",
    "changeme",
    "password",
    "postgres",
    "twiggy",
}


class Settings(BaseSettings):
    """Validated application configuration loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Twiggy Genie API")
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Authoritative PostgreSQL 16 database URL (never silently substitute SQLite)
    database_url: str = Field(
        default="postgresql+psycopg://twiggy:change_me_local_only@localhost:5432/twiggy_genie"
    )
    db_connect_timeout_seconds: int = Field(default=15, ge=1, le=60)

    # Simulation fee defaults (ADR-009: integer paise; NOT real-world tax/GST)
    default_delivery_fee_paise: int = Field(default=0, ge=0)
    default_tax_paise: int = Field(default=0, ge=0)
    high_value_threshold_paise: int = Field(
        default=MANDATORY_HIGH_VALUE_THRESHOLD_PAISE,
        gt=0,
        le=MANDATORY_HIGH_VALUE_THRESHOLD_PAISE,
    )

    # Simulated ETA & order lifecycle defaults (Phase 3)
    eta_road_factor: float = Field(default=1.3, ge=1.0, le=3.0)
    eta_avg_speed_kmh: float = Field(default=20.0, gt=0.0, le=100.0)
    eta_min_travel_minutes: int = Field(default=5, ge=1, le=60)
    confirmation_expire_minutes: int = Field(default=10, ge=1, le=120)
    order_stage_interval_seconds: int = Field(default=30, ge=1, le=3600)
    order_lifecycle_poll_seconds: float = Field(default=2.0, ge=0.2, le=60.0)
    order_sse_poll_seconds: float = Field(default=1.0, ge=0.1, le=15.0)
    order_sse_heartbeat_seconds: float = Field(default=15.0, ge=1.0, le=60.0)

    # Official untouched dataset directory
    data_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[3] / "data"
    )

    # Auth settings (enforced starting Phase 2; rejected if unsafe in staging/production)
    jwt_secret_key: str = "replace_with_32_byte_random_hex_before_phase_2"
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "twiggy-genie"
    jwt_audience: str = "twiggy-genie-api"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    refresh_cookie_name: str = "twiggy_refresh_token"
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_secure: bool | None = None
    auth_rate_limit_max_attempts: int = Field(default=20, ge=1, le=1000)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    eval_rate_limit_max_attempts: int = Field(default=120, ge=1, le=10000)
    eval_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    # Optional LLM & Agent settings (Phase 5 + Groq primary / Gemini secondary)
    llm_provider: str | None = "groq"
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_whisper_model: str = "whisper-large-v3-turbo"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    agent_max_tool_calls: int = Field(default=12, ge=1, le=30)
    agent_max_iterations: int = Field(default=8, ge=1, le=20)
    agent_request_timeout_seconds: int = Field(default=30, ge=5, le=120)
    agent_mcp_base_url: str = "http://127.0.0.1:8000"
    genie_rate_limit_max_attempts: int = Field(default=30, ge=1, le=1000)
    genie_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    # MCP Transport Security (DNS rebinding protection)
    mcp_enable_dns_rebinding_protection: bool = True
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,testserver"

    @field_validator("database_url")
    @classmethod
    def require_postgresql_url(cls, value: str) -> str:
        normalized = value.strip()
        if normalized.startswith("sqlite"):
            raise ValueError(
                "SQLite is not permitted for Twiggy Genie. Configure a PostgreSQL 16 URL."
            )
        if not normalized.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError(
                "DATABASE_URL must start with 'postgresql://' or 'postgresql+psycopg://'."
            )
        return normalized

    @model_validator(mode="after")
    def enforce_production_safety(self) -> "Settings":
        port = os.environ.get("PORT", "").strip()
        if (
            port.isdigit()
            and self.agent_mcp_base_url == "http://127.0.0.1:8000"
            and "AGENT_MCP_BASE_URL" not in os.environ
        ):
            self.agent_mcp_base_url = f"http://127.0.0.1:{port}"
        if self.environment in ("staging", "production"):
            if self.llm_provider == "deterministic_test":
                raise ValueError("deterministic_test LLM provider is prohibited in staging/production.")
            secret = self.jwt_secret_key.strip()
            if secret.lower() in _UNSAFE_JWT_PLACEHOLDERS or len(secret) < 32:
                raise ValueError(
                    "Staging/production requires a strong JWT_SECRET_KEY (>= 32 characters, not a placeholder)."
                )
            parsed = urlsplit(self.database_url)
            raw_password = unquote(parsed.password or "").strip().lower()
            if raw_password in _UNSAFE_DB_PASSWORDS:
                raise ValueError(
                    "Staging/production DATABASE_URL must not use a missing or unsafe default password."
                )
        return self

    @property
    def cookie_secure(self) -> bool:
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.environment in ("staging", "production")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def mcp_allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.mcp_allowed_hosts.split(",") if host.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        """Ensure Psycopg 3 driver prefix when given a bare postgresql:// URL."""
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.database_url


def escape_alembic_url(url: str) -> str:
    """Escape '%' so configparser-backed Alembic options preserve percent-encoded passwords."""
    return url.replace("%", "%%")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
