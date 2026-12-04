"""Unit tests for LLM provider adapters, validation, retries, and secret redaction."""

import pytest

from app.core.config import Settings
from app.core.exceptions import LLMOutputValidationError, LLMProviderError
from app.llm.base import ClassificationOutput, parse_and_validate_json, sanitize_error_message
from app.llm.factory import get_llm_provider
from app.llm.mock import MockLLMProvider


def test_factory_defaults_to_mock_provider() -> None:
    settings = Settings()
    provider = get_llm_provider(settings)
    assert isinstance(provider, MockLLMProvider)


def test_factory_requires_api_key_for_paid_providers() -> None:
    with pytest.raises(LLMProviderError, match="OPENAI_API_KEY"):
        get_llm_provider(Settings(llm_provider="openai", openai_api_key=""))

    with pytest.raises(LLMProviderError, match="ANTHROPIC_API_KEY"):
        get_llm_provider(Settings(llm_provider="anthropic", anthropic_api_key=""))

    with pytest.raises(LLMProviderError, match="GEMINI_API_KEY"):
        get_llm_provider(Settings(llm_provider="gemini", gemini_api_key=""))


async def test_mock_provider_deterministic_classification() -> None:
    provider = MockLLMProvider()
    res1 = await provider.classify_complaint(
        reason_text="My headphones in order ORD-1001 arrived broken and cracked ($49.99).",
    )
    res2 = await provider.classify_complaint(
        reason_text="My headphones in order ORD-1001 arrived broken and cracked ($49.99).",
    )
    assert res1 == res2
    assert res1.category == "damaged"
    assert res1.extracted_order_ref == "ORD-1001"
    assert res1.extracted_amount_cents == 4999
    assert res1.provider_mode == "mock_deterministic"


def test_parse_and_validate_json_rejects_malformed_and_invalid_schema() -> None:
    with pytest.raises(LLMOutputValidationError, match="malformed JSON"):
        parse_and_validate_json("{not valid json", ClassificationOutput, provider_name="test")

    with pytest.raises(LLMOutputValidationError, match="failed validation"):
        parse_and_validate_json(
            '{"category": "invalid_cat", "confidence": 2.5}',
            ClassificationOutput,
            provider_name="test",
        )


def test_sanitize_error_message_redacts_secrets() -> None:
    msg = "Failed with sk-secret1234567890 and Bearer eyJhbGciOiJIUzI1NiJ9.abc"
    cleaned = sanitize_error_message(msg, secrets=["sk-secret1234567890"])
    assert "sk-secret1234567890" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "***REDACTED***" in cleaned
