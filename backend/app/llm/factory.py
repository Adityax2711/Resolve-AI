"""Environment-based LLM provider factory."""

from app.core.config import Settings, get_settings
from app.core.exceptions import LLMProviderError
from app.llm.anthropic_adapter import AnthropicLLMProvider
from app.llm.base import LLMProvider
from app.llm.gemini_adapter import GeminiLLMProvider
from app.llm.mock import MockLLMProvider
from app.llm.openai_adapter import OpenAILLMProvider


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Instantiate the configured LLM provider adapter."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider

    if provider == "mock":
        return MockLLMProvider(
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    if provider == "openai":
        return OpenAILLMProvider(
            api_key=cfg.openai_api_key,
            model=cfg.llm_model or "gpt-4o-mini",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    if provider == "anthropic":
        return AnthropicLLMProvider(
            api_key=cfg.anthropic_api_key,
            model=cfg.llm_model or "claude-3-5-haiku-latest",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    if provider == "gemini":
        return GeminiLLMProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.llm_model or "gemini-2.0-flash",
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )

    raise LLMProviderError(f"Unsupported LLM_PROVIDER: {provider}")
