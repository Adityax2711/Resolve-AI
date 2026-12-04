"""Validated environment settings for ResolveAI."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    db_echo: bool = False

    # Redis
    redis_url: str = "redis://127.0.0.1:6379/0"
    sse_heartbeat_seconds: float = Field(default=15.0, ge=0.2, le=120.0)

    # Security & JWT
    jwt_secret_key: str = Field(
        default="dev-only-change-this-secret-key-at-least-32-chars",
        min_length=32,
    )
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=15, ge=1, le=10080)
    jwt_refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    allow_self_registration: bool = True

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Bootstrapping & Guardrails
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

    @field_validator("database_url", "test_database_url")
    @classmethod
    def validate_async_postgres_url(cls, value: str) -> str:
        """Ensure SQLAlchemy asyncpg scheme is used for async database access."""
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

    @property
    def sync_database_url(self) -> str:
        """Return a psycopg-compatible synchronous URL for Alembic tooling."""
        return self.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)


@lru_cache
def get_settings() -> Settings:
    """Return cached application Settings singleton."""
    return Settings()
