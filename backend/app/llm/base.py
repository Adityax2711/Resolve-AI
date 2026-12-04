"""Provider-independent LLM integration interface and structured output schemas."""

import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError

from app.core.exceptions import LLMOutputValidationError, LLMProviderError
from app.observability.langfuse import get_langfuse_tracker
from app.observability.metrics import (
    LLM_ERRORS_TOTAL,
    LLM_REQUEST_DURATION_SECONDS,
    LLM_REQUESTS_TOTAL,
    LLM_TOKENS_TOTAL,
)
from app.observability.tracing import trace_span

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
    model_name: str = "default"

    def __init__(self, *, timeout_seconds: float = 30.0, max_retries: int = 2) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._last_usage: dict[str, int] | None = None

    async def _observe_call(
        self,
        *,
        operation: str,
        input_payload: dict[str, Any],
        coro_factory: Any,
    ) -> Any:
        """Execute an LLM call with Prometheus metrics, OTel span, and redacted Langfuse trace."""
        tracker = get_langfuse_tracker()
        model = getattr(self, "_model", self.model_name)
        start = time.perf_counter()
        self._last_usage = None

        with (
            trace_span(
                f"llm.{operation}",
                {"llm.provider": self.provider_name, "llm.model": model},
            ),
            tracker.observe_generation(
                name=f"llm_{operation}",
                provider=self.provider_name,
                model=model,
                input_payload=input_payload,
            ) as lf_gen,
        ):
            try:
                result = await coro_factory()
            except Exception as exc:
                duration = time.perf_counter() - start
                LLM_REQUESTS_TOTAL.labels(
                    provider=self.provider_name,
                    operation=operation,
                    status="error",
                ).inc()
                LLM_REQUEST_DURATION_SECONDS.labels(
                    provider=self.provider_name,
                    operation=operation,
                ).observe(duration)
                LLM_ERRORS_TOTAL.labels(
                    provider=self.provider_name,
                    error_type=exc.__class__.__name__,
                ).inc()
                tracker.record_generation_result(lf_gen, error=str(exc))
                raise

            duration = time.perf_counter() - start
            LLM_REQUESTS_TOTAL.labels(
                provider=self.provider_name,
                operation=operation,
                status="ok",
            ).inc()
            LLM_REQUEST_DURATION_SECONDS.labels(
                provider=self.provider_name,
                operation=operation,
            ).observe(duration)
            if self._last_usage:
                for token_type, count in self._last_usage.items():
                    LLM_TOKENS_TOTAL.labels(
                        provider=self.provider_name,
                        token_type=token_type,
                    ).inc(count)
            output_data = result.model_dump(mode="json") if hasattr(result, "model_dump") else {}
            tracker.record_generation_result(
                lf_gen,
                output=output_data,
                usage_details=self._last_usage,
            )
            return result

    async def run_classify_observed(
        self,
        *,
        reason_text: str,
        order_ref: str | None = None,
        requested_amount_cents: int | None = None,
        currency: str = "USD",
    ) -> ClassificationOutput:
        """Run classify_complaint wrapped in Langfuse, OTel, and Prometheus observability."""
        result: ClassificationOutput = await self._observe_call(
            operation="classify",
            input_payload={
                "reason_text": reason_text,
                "order_ref": order_ref,
                "requested_amount_cents": requested_amount_cents,
                "currency": currency,
            },
            coro_factory=lambda: self.classify_complaint(
                reason_text=reason_text,
                order_ref=order_ref,
                requested_amount_cents=requested_amount_cents,
                currency=currency,
            ),
        )
        return result

    async def run_recommend_observed(
        self,
        *,
        classification: dict[str, Any],
        evidence: dict[str, Any],
        policy_results: dict[str, Any],
        risk_assessment: dict[str, Any],
    ) -> RecommendationOutput:
        """Run generate_recommendation wrapped in Langfuse, OTel, and Prometheus observability."""
        result: RecommendationOutput = await self._observe_call(
            operation="recommend",
            input_payload={
                "classification": classification,
                "risk_assessment": risk_assessment,
            },
            coro_factory=lambda: self.generate_recommendation(
                classification=classification,
                evidence=evidence,
                policy_results=policy_results,
                risk_assessment=risk_assessment,
            ),
        )
        return result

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
