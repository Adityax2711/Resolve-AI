"""Provider-independent LLM integration interface and structured output schemas."""

import asyncio
import json
import re
from abc import ABC, abstractmethod
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError

from app.core.exceptions import LLMOutputValidationError, LLMProviderError

SchemaT = TypeVar("SchemaT", bound=BaseModel)

AllowedCategory = Literal[
    "damaged",
    "wrong_item",
    "missing_item",
    "late_delivery",
    "changed_mind",
    "duplicate_charge",
    "other",
]

AllowedRecommendationAction = Literal[
    "ELIGIBLE_FOR_AUTOMATIC_REVIEW",
    "REQUIRES_HUMAN_REVIEW",
    "NOT_ELIGIBLE",
    "NEEDS_MORE_INFORMATION",
]


class ClassificationOutput(BaseModel):
    """Structured complaint classification produced by an LLM provider."""

    category: AllowedCategory
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str = Field(min_length=1, max_length=1000)
    extracted_order_ref: str | None = Field(default=None, max_length=128)
    extracted_amount_cents: int | None = Field(default=None, gt=0)
    extracted_currency: str | None = Field(default=None, min_length=3, max_length=8)
    missing_information: list[str] = Field(default_factory=list)
    provider_mode: str = Field(default="mock")


class RecommendationOutput(BaseModel):
    """Advisory AI recommendation (never financial authorization)."""

    action: AllowedRecommendationAction
    reasoning: str = Field(min_length=1, max_length=2000)
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    suggested_amount_cents: int | None = Field(default=None, ge=0)
    suggested_currency: str | None = Field(default=None, min_length=3, max_length=8)
    provider_mode: str = Field(default="mock")


def sanitize_error_message(message: str, secrets: list[str] | None = None) -> str:
    """Redact potential API keys or bearer tokens from error strings."""
    cleaned = message
    for secret in secrets or []:
        if secret and len(secret) >= 6:
            cleaned = cleaned.replace(secret, "***REDACTED***")
    cleaned = re.sub(
        r"(sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]+)",
        "***REDACTED***",
        cleaned,
    )
    return cleaned


def parse_and_validate_json(
    raw_text: str,
    schema: type[SchemaT],
    *,
    provider_name: str,
) -> SchemaT:
    """Parse raw JSON (stripping optional markdown fences) and validate with Pydantic."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMOutputValidationError(
            f"Provider '{provider_name}' returned malformed JSON: {exc.msg}"
        ) from exc

    try:
        return schema.model_validate(payload)
    except ValidationError as exc:
        raise LLMOutputValidationError(
            f"Provider '{provider_name}' output failed validation: {exc.error_count()} errors"
        ) from exc


class LLMProvider(ABC):
    """Abstract provider interface for complaint classification and advisory recommendations."""

    provider_name: str = "base"

    def __init__(self, *, timeout_seconds: float = 30.0, max_retries: int = 2) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    async def _run_with_retries(
        self,
        coro_factory: Any,
        *,
        secrets: list[str] | None = None,
    ) -> Any:
        """Execute an async provider call with timeout and bounded exponential backoff."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.wait_for(coro_factory(), timeout=self.timeout_seconds)
            except LLMOutputValidationError:
                raise
            except TimeoutError as exc:
                last_error = LLMProviderError(
                    f"Provider '{self.provider_name}' timed out after {self.timeout_seconds}s"
                )
                last_error.__cause__ = exc
            except LLMProviderError as exc:
                last_error = LLMProviderError(sanitize_error_message(str(exc), secrets))
                last_error.__cause__ = exc
            except Exception as exc:
                last_error = LLMProviderError(
                    sanitize_error_message(
                        f"Provider '{self.provider_name}' request failed: {exc}",
                        secrets,
                    )
                )
                last_error.__cause__ = exc

            if attempt < self.max_retries:
                await asyncio.sleep(0.25 * (2**attempt))

        assert last_error is not None
        raise last_error

    @abstractmethod
    async def classify_complaint(
        self,
        *,
        reason_text: str,
        order_ref: str | None = None,
        requested_amount_cents: int | None = None,
        currency: str = "USD",
    ) -> ClassificationOutput:
        """Classify a customer refund complaint into a structured schema."""

    @abstractmethod
    async def generate_recommendation(
        self,
        *,
        classification: dict[str, Any],
        evidence: dict[str, Any],
        policy_results: dict[str, Any],
        risk_assessment: dict[str, Any],
    ) -> RecommendationOutput:
        """Generate an advisory recommendation from investigation context."""
