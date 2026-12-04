"""OpenAI LLM provider adapter using async HTTPX and strict Pydantic validation."""

import json
from typing import Any

import httpx

from app.core.exceptions import LLMProviderError
from app.llm.base import (
    ClassificationOutput,
    LLMProvider,
    RecommendationOutput,
    parse_and_validate_json,
)

_CLASSIFY_SYSTEM_PROMPT = (
    "You are an e-commerce refund investigation classifier. "
    "Return ONLY valid JSON matching keys: category (one of damaged, wrong_item, missing_item, "
    "late_delivery, changed_mind, duplicate_charge, other), confidence (0..1), summary, "
    "extracted_order_ref (string or null), extracted_amount_cents (int > 0 or null), "
    "extracted_currency (string or null), missing_information (list of strings)."
)

_RECOMMEND_SYSTEM_PROMPT = (
    "You are an advisory refund investigator. Never authorize funds. "
    "Return ONLY valid JSON matching keys: action (one of ELIGIBLE_FOR_AUTOMATIC_REVIEW, "
    "REQUIRES_HUMAN_REVIEW, NOT_ELIGIBLE, NEEDS_MORE_INFORMATION), reasoning, "
    "supporting_evidence (list of strings), missing_information (list of strings), "
    "suggested_amount_cents (int >= 0 or null), suggested_currency (string or null)."
)


class OpenAILLMProvider(LLMProvider):
    """Optional OpenAI adapter."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds, max_retries=max_retries)
        if not api_key.strip():
            raise LLMProviderError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        self._api_key = api_key
        self._model = model or "gpt-4o-mini"

    async def _chat_json(self, *, system_prompt: str, user_payload: dict[str, Any]) -> str:
        async def _call() -> str:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self._model,
                        "temperature": 0.0,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": json.dumps(user_payload)},
                        ],
                    },
                )
            if response.status_code >= 400:
                raise LLMProviderError(f"OpenAI API returned HTTP {response.status_code}")
            data = response.json()
            return str(data["choices"][0]["message"]["content"])

        return str(await self._run_with_retries(_call, secrets=[self._api_key]))

    async def classify_complaint(
        self,
        *,
        reason_text: str,
        order_ref: str | None = None,
        requested_amount_cents: int | None = None,
        currency: str = "USD",
    ) -> ClassificationOutput:
        raw = await self._chat_json(
            system_prompt=_CLASSIFY_SYSTEM_PROMPT,
            user_payload={
                "reason_text": reason_text,
                "order_ref": order_ref,
                "requested_amount_cents": requested_amount_cents,
                "currency": currency,
            },
        )
        result = parse_and_validate_json(
            raw, ClassificationOutput, provider_name=self.provider_name
        )
        result.provider_mode = f"openai:{self._model}"
        return result

    async def generate_recommendation(
        self,
        *,
        classification: dict[str, Any],
        evidence: dict[str, Any],
        policy_results: dict[str, Any],
        risk_assessment: dict[str, Any],
    ) -> RecommendationOutput:
        raw = await self._chat_json(
            system_prompt=_RECOMMEND_SYSTEM_PROMPT,
            user_payload={
                "classification": classification,
                "evidence": evidence,
                "policy_results": policy_results,
                "risk_assessment": risk_assessment,
            },
        )
        result = parse_and_validate_json(
            raw, RecommendationOutput, provider_name=self.provider_name
        )
        result.provider_mode = f"openai:{self._model}"
        return result
