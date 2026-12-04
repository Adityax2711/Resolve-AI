"""Google Gemini LLM provider adapter using async HTTPX and strict Pydantic validation."""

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
from app.llm.openai_adapter import _CLASSIFY_SYSTEM_PROMPT, _RECOMMEND_SYSTEM_PROMPT


class GeminiLLMProvider(LLMProvider):
    """Optional Google Gemini adapter."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.0-flash",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds, max_retries=max_retries)
        if not api_key.strip():
            raise LLMProviderError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        self._api_key = api_key
        self._model = model or "gemini-2.0-flash"

    async def _generate_json(self, *, system_prompt: str, user_payload: dict[str, Any]) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )

        async def _call() -> str:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    url,
                    headers={
                        "x-goog-api-key": self._api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"parts": [{"text": json.dumps(user_payload)}]}],
                        "generationConfig": {
                            "temperature": 0.0,
                            "responseMimeType": "application/json",
                        },
                    },
                )
            if response.status_code >= 400:
                raise LLMProviderError(f"Gemini API returned HTTP {response.status_code}")
            data = response.json()
            return str(data["candidates"][0]["content"]["parts"][0]["text"])

        return str(await self._run_with_retries(_call, secrets=[self._api_key]))

    async def classify_complaint(
        self,
        *,
        reason_text: str,
        order_ref: str | None = None,
        requested_amount_cents: int | None = None,
        currency: str = "USD",
    ) -> ClassificationOutput:
        raw = await self._generate_json(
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
        result.provider_mode = f"gemini:{self._model}"
        return result

    async def generate_recommendation(
        self,
        *,
        classification: dict[str, Any],
        evidence: dict[str, Any],
        policy_results: dict[str, Any],
        risk_assessment: dict[str, Any],
    ) -> RecommendationOutput:
        raw = await self._generate_json(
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
        result.provider_mode = f"gemini:{self._model}"
        return result
