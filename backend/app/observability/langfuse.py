"""Langfuse AI observability integration with mandatory PII/secret redaction and no-op fallback."""

import contextlib
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.core.config import Settings, get_settings
from app.observability.redaction import redact_payload

logger = logging.getLogger(__name__)


class LangfuseTracker:
    """Failure-isolated Langfuse wrapper supporting graceful no-op mode when disabled."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client: Any = None
        if (
            self._settings.langfuse_enabled
            and self._settings.langfuse_public_key.strip()
            and self._settings.langfuse_secret_key.strip()
        ):
            try:
                from langfuse import Langfuse

                self._client = Langfuse(
                    public_key=self._settings.langfuse_public_key,
                    secret_key=self._settings.langfuse_secret_key,
                    base_url=self._settings.langfuse_base_url,
                    tracing_enabled=True,
                )
            except Exception as exc:
                logger.warning("Langfuse initialization failed; using no-op mode: %s", exc)
                self._client = None

    @property
    def is_enabled(self) -> bool:
        """Return True if Langfuse client is initialized and active."""
        return self._client is not None

    @contextmanager
    def observe_investigation(
        self,
        *,
        case_id: str,
        run_id: str,
        thread_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[Any]:
        """Trace an investigation workflow run in Langfuse with redacted metadata."""
        if self._client is None:
            yield None
            return
        safe_meta = redact_payload(
            {
                "case_id": case_id,
                "run_id": run_id,
                "thread_id": thread_id,
                **(metadata or {}),
            }
        )
        obs_cm: Any = None
        obs: Any = None
        try:
            obs_cm = self._client.start_as_current_observation(
                name="refund_investigation",
                as_type="agent",
                metadata=safe_meta,
            )
            obs = obs_cm.__enter__()
        except Exception as exc:
            logger.warning("Langfuse investigation observation error (ignored): %s", exc)
            obs_cm = None
            obs = None

        try:
            yield obs
        finally:
            if obs_cm is not None:
                with contextlib.suppress(Exception):
                    obs_cm.__exit__(*sys.exc_info())

    @contextmanager
    def observe_generation(
        self,
        *,
        name: str,
        provider: str,
        model: str,
        input_payload: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[Any]:
        """Trace an LLM provider call in Langfuse with strict PII/secret redaction."""
        if self._client is None:
            yield None
            return
        safe_input = redact_payload(input_payload)
        safe_meta = redact_payload({"provider": provider, **(metadata or {})})
        gen_cm: Any = None
        gen: Any = None
        try:
            gen_cm = self._client.start_as_current_observation(
                name=name,
                as_type="generation",
                model=model,
                input=safe_input,
                metadata=safe_meta,
            )
            gen = gen_cm.__enter__()
        except Exception as exc:
            logger.warning("Langfuse generation observation error (ignored): %s", exc)
            gen_cm = None
            gen = None

        try:
            yield gen
        finally:
            if gen_cm is not None:
                with contextlib.suppress(Exception):
                    gen_cm.__exit__(*sys.exc_info())

    def record_generation_result(
        self,
        observation: Any,
        *,
        output: Any = None,
        usage_details: dict[str, int] | None = None,
        error: str | None = None,
    ) -> None:
        """Safely update a Langfuse generation observation with redacted output or error."""
        if observation is None:
            return
        try:
            kwargs: dict[str, Any] = {}
            if output is not None:
                kwargs["output"] = redact_payload(output)
            if usage_details:
                kwargs["usage_details"] = usage_details
            if error is not None:
                kwargs["level"] = "ERROR"
                kwargs["status_message"] = str(redact_payload(error))
            if kwargs:
                observation.update(**kwargs)
        except Exception as exc:
            logger.warning("Langfuse update failed (ignored): %s", exc)

    def flush(self) -> None:
        """Flush buffered Langfuse events safely."""
        if self._client is None:
            return
        try:
            self._client.flush()
        except Exception as exc:
            logger.warning("Langfuse flush error (ignored): %s", exc)


_default_tracker: LangfuseTracker | None = None


def get_langfuse_tracker() -> LangfuseTracker:
    """Return process-scoped LangfuseTracker singleton."""
    global _default_tracker
    if _default_tracker is None:
        _default_tracker = LangfuseTracker()
    return _default_tracker
