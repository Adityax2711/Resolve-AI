"""Validated environment settings for ResolveAI."""

import ipaddress
import os
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_DEFAULT_JWT_SECRET = "dev-only-change-this-secret-key-at-least-32-chars"


def _normalize_asyncpg_url(value: str) -> str:
    """Normalize Neon/Postgres URIs to asyncpg scheme and asyncpg-compatible SSL params."""
    if value.startswith("postgres://"):
        value = value.replace("postgres://", "postgresql+asyncpg://", 1)
    elif value.startswith("postgresql://"):
        value = value.replace("postgresql://", "postgresql+asyncpg://", 1)
    if not value.startswith("postgresql+asyncpg://"):
        raise ValueError("Database URL must use a PostgreSQL scheme.")

    parts = urlsplit(value)
    if not parts.query:
        return value

    query_pairs: list[tuple[str, str]] = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        if k == "channel_binding":
            continue
        if k == "sslmode":
            ssl_val = "require" if v in ("require", "verify-full", "verify-ca") else v
            query_pairs.append(("ssl", ssl_val))
        else:
            query_pairs.append((k, v))
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query_pairs), parts.fragment)
    )


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "ResolveAI"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://resolveai:resolveai_dev_password@127.0.0.1:5432/resolveai"
    )
    test_database_url: str = Field(
        default="postgresql+asyncpg://resolveai:resolveai_dev_password@127.0.0.1:5432/resolveai_test"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_echo: bool = False

    # Redis
    redis_url: str = "redis://127.0.0.1:6379/0"
    sse_heartbeat_seconds: float = Field(default=15.0, ge=0.2, le=120.0)

    # Security & JWT
    auth_required: bool = False
    jwt_secret_key: str = Field(
        default=DEV_DEFAULT_JWT_SECRET,
        min_length=32,
    )
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=15, ge=1, le=10080)
    jwt_refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    allow_self_registration: bool = True

    # Rate Limiting, Proxies & Security Headers
    rate_limit_enabled: bool = True
    rate_limit_fallback_mode: Literal["fail_closed", "memory"] = "fail_closed"
    auth_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    api_rate_limit_per_minute: int = Field(default=120, ge=1, le=10000)
    trusted_proxy_cidrs: list[str] = Field(default_factory=list)
    metrics_bearer_token: str = ""
    hsts_max_age_seconds: int = Field(default=31536000, ge=0)

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Bootstrapping & Guardrails
    auto_run_migrations: bool = False
    seed_on_startup: bool = True
    llm_provider: Literal["mock", "openai", "anthropic", "gemini"] = "mock"
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    retrieval_mode: Literal["postgres_fts", "hybrid_pgvector_fts"] = "postgres_fts"
    embedding_provider: Literal["none", "openai", "gemini"] = "none"
    embedding_model: str = ""
    embedding_dimensions: int = Field(default=1536, ge=64, le=4096)
    autonomous_refund_cap_cents: int = Field(default=15000, ge=100)
    reviewer_refund_cap_cents: int = Field(default=50000, ge=100)
    risk_auto_approve_max_score: int = Field(default=35, ge=0, le=100)
    default_currency: str = Field(default="USD", min_length=3, max_length=8)

    # Observability (Langfuse, OpenTelemetry, Prometheus)
    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    otel_enabled: bool = False
    otel_service_name: str = "resolveai-backend"
    otel_exporter_otlp_endpoint: str = ""
    metrics_enabled: bool = True

    # Optional external API keys (never required in mock/FTS local mode)
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""

    @model_validator(mode="before")
    @classmethod
    def apply_vercel_storage_fallbacks(cls, data: Any) -> Any:
        """Accept Marketplace POSTGRES_URL / KV_URL aliases automatically when running on Vercel."""
        if not isinstance(data, dict) or not os.environ.get("VERCEL"):
            return data
        if (
            "database_url" not in data
            and "DATABASE_URL" not in os.environ
            and os.environ.get("POSTGRES_URL")
        ):
            data["database_url"] = os.environ["POSTGRES_URL"]
        if "redis_url" not in data and "REDIS_URL" not in os.environ and os.environ.get("KV_URL"):
            data["redis_url"] = os.environ["KV_URL"]
        return data

    @field_validator("database_url", "test_database_url")
    @classmethod
    def validate_async_postgres_url(cls, value: str) -> str:
        """Ensure SQLAlchemy asyncpg scheme is used (or normalized on Vercel Marketplace)."""
        if os.environ.get("VERCEL"):
            return _normalize_asyncpg_url(value)
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("Database URL must use the 'postgresql+asyncpg://' scheme.")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        """Ensure Redis URL uses redis:// or rediss:// scheme."""
        if not (value.startswith("redis://") or value.startswith("rediss://")):
            raise ValueError("REDIS_URL must start with 'redis://' or 'rediss://'.")
        return value

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def validate_trusted_proxy_cidrs(cls, values: list[str]) -> list[str]:
        """Validate that all configured trusted proxy entries are valid IP addresses or CIDRs."""
        for entry in values:
            ipaddress.ip_network(entry, strict=False)
        return values

    @model_validator(mode="after")
    def validate_production_guardrails(self) -> "Settings":
        """Enforce non-negotiable security guardrails outside local development/test."""
        if self.app_env in ("staging", "production"):
            if self.jwt_secret_key.strip() == DEV_DEFAULT_JWT_SECRET or len(
                self.jwt_secret_key.strip()
            ) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be overridden with a unique 32+ char secret in "
                    f"{self.app_env}."
                )
            if self.debug:
                raise ValueError(f"DEBUG=true is forbidden when APP_ENV={self.app_env}.")
            if any(origin.strip() == "*" for origin in self.cors_origins):
                raise ValueError(
                    f"Wildcard CORS origin '*' is forbidden when APP_ENV={self.app_env}."
                )
            if self.rate_limit_fallback_mode == "memory":
                raise ValueError(
                    "RATE_LIMIT_FALLBACK_MODE=memory is forbidden in staging/production; "
                    "rate limiting must fail closed if Redis is unavailable."
                )
        return self

    @property
    def sync_database_url(self) -> str:
        """Return a psycopg-compatible synchronous URL for Alembic tooling."""
        return self.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)


@lru_cache
def get_settings() -> Settings:
    """Return cached application Settings singleton."""
    return Settings()
