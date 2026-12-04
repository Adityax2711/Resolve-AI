"""Unit tests for environment validation, JWT, password hashing, and RBAC."""

import uuid

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    role_has_permission,
    verify_password,
)
from app.services.audit_service import GENESIS_HASH, compute_entry_hash


def test_settings_defaults_offline_zero_key_mode() -> None:
    """Verify default config enables local mock LLM and offline PostgreSQL FTS."""
    cfg = Settings()
    assert cfg.llm_provider == "mock"
    assert cfg.retrieval_mode == "postgres_fts"
    assert cfg.autonomous_refund_cap_cents == 15000
    assert cfg.sync_database_url.startswith("postgresql+psycopg://")


def test_settings_rejects_sync_database_url() -> None:
    """Reject non-asyncpg database URLs at startup validation."""
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql://user:pass@localhost:5432/db")


def test_settings_rejects_short_jwt_secret() -> None:
    """Reject weak JWT secret keys under 32 characters."""
    with pytest.raises(ValidationError):
        Settings(jwt_secret_key="too-short")


def test_password_hashing_and_jwt_roundtrip() -> None:
    """Verify Argon2id password verification and JWT encode/decode roundtrip."""
    hashed = hash_password("StrongPassword!123")
    assert hashed != "StrongPassword!123"
    assert verify_password("StrongPassword!123", hashed) is True
    assert verify_password("WrongPassword", hashed) is False

    token = create_access_token(
        subject="00000000-0000-0000-0000-000000000001",
        role="reviewer",
        email="reviewer@resolveai.dev",
    )
    decoded = decode_access_token(token)
    assert decoded["sub"] == "00000000-0000-0000-0000-000000000001"
    assert decoded["role"] == "reviewer"


def test_rbac_hierarchy() -> None:
    """Verify RBAC minimum role ordering."""
    assert role_has_permission("admin", "analyst") is True
    assert role_has_permission("senior_reviewer", "reviewer") is True
    assert role_has_permission("reviewer", "senior_reviewer") is False
    assert role_has_permission("analyst", "reviewer") is False


def test_audit_hash_determinism_and_sensitivity() -> None:
    """Verify canonical SHA-256 audit hash is deterministic and sensitive to tampering."""
    event_id = uuid.UUID("11111111-1111-1111-1111-111111111111")
    h1 = compute_entry_hash(
        event_id=event_id,
        case_id=None,
        actor_type="system",
        actor_id="seed",
        action="SYSTEM_SEEDED",
        resource_type="system",
        resource_id="bootstrap",
        details={"b": 2, "a": 1},
        prev_hash=GENESIS_HASH,
    )
    h2 = compute_entry_hash(
        event_id=event_id,
        case_id=None,
        actor_type="system",
        actor_id="seed",
        action="SYSTEM_SEEDED",
        resource_type="system",
        resource_id="bootstrap",
        details={"a": 1, "b": 2},
        prev_hash=GENESIS_HASH,
    )
    h_tampered = compute_entry_hash(
        event_id=event_id,
        case_id=None,
        actor_type="system",
        actor_id="seed",
        action="SYSTEM_SEEDED",
        resource_type="system",
        resource_id="bootstrap",
        details={"a": 99, "b": 2},
        prev_hash=GENESIS_HASH,
    )
    assert h1 == h2
    assert len(h1) == 64
    assert h1 != h_tampered


def test_production_guardrails_reject_insecure_defaults() -> None:
    """Reject dev JWT secret, debug mode, wildcard CORS, and memory rate-limit in prod."""
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(app_env="production", debug=False)

    with pytest.raises(ValidationError, match="DEBUG=true"):
        Settings(
            app_env="production",
            debug=True,
            jwt_secret_key="prod-unique-secret-key-at-least-32-characters-long",
        )

    with pytest.raises(ValidationError, match="Wildcard CORS"):
        Settings(
            app_env="production",
            debug=False,
            jwt_secret_key="prod-unique-secret-key-at-least-32-characters-long",
            cors_origins=["*"],
        )

    with pytest.raises(ValidationError, match="RATE_LIMIT_FALLBACK_MODE=memory"):
        Settings(
            app_env="staging",
            debug=False,
            jwt_secret_key="staging-unique-secret-key-at-least-32-chars-long",
            rate_limit_fallback_mode="memory",
        )

    with pytest.raises(ValidationError):
        Settings(trusted_proxy_cidrs=["not-a-valid-cidr"])

    valid_prod = Settings(
        app_env="production",
        debug=False,
        jwt_secret_key="prod-unique-secret-key-at-least-32-characters-long",
        cors_origins=["https://ops.resolveai.example.com"],
        rate_limit_fallback_mode="fail_closed",
        trusted_proxy_cidrs=["10.0.0.0/8"],
    )
    assert valid_prod.app_env == "production"
    assert valid_prod.rate_limit_fallback_mode == "fail_closed"


def test_vercel_neon_and_upstash_url_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    """Normalize Neon POSTGRES_URL sslmode and Upstash KV_URL when running on Vercel."""
    from app.agent.checkpointer import to_psycopg_conn_string

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv(
        "POSTGRES_URL",
        "postgresql://user:pass@ep-demo.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
    )
    monkeypatch.setenv("KV_URL", "rediss://default:secret@demo.upstash.io:6379")

    cfg = Settings(_env_file=None)  # type: ignore[call-arg]
    assert cfg.database_url == (
        "postgresql+asyncpg://user:pass@ep-demo.us-east-1.aws.neon.tech/neondb?ssl=require"
    )
    assert cfg.redis_url == "rediss://default:secret@demo.upstash.io:6379"
    assert (
        to_psycopg_conn_string(cfg.database_url)
        == "postgresql://user:pass@ep-demo.us-east-1.aws.neon.tech/neondb?sslmode=require"
    )
