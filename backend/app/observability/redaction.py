"""Privacy redaction and data minimization helpers for logs, audit APIs, and Langfuse."""

import re
from typing import Any

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_TOKEN_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}|"
    r"pk-lf-[A-Za-z0-9_\-]{6,}|sk-lf-[A-Za-z0-9_\-]{6,}|"
    r"Bearer\s+[A-Za-z0-9._\-]+)"
)

_SENSITIVE_KEYS = frozenset(
    {
        "email",
        "customer_email",
        "recipient_email",
        "full_name",
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "authorization_token",
        "authorization_ref",
        "api_key",
        "secret",
        "secret_key",
        "card_number",
        "payment_info",
    }
)


def redact_text(value: str) -> str:
    """Scrub emails, tokens, and API keys from free-text strings."""
    cleaned = _TOKEN_RE.sub("[SECRET_REDACTED]", value)
    cleaned = _EMAIL_RE.sub("[EMAIL_REDACTED]", cleaned)
    return cleaned


def redact_payload(data: Any) -> Any:
    """Recursively redact sensitive keys and PII strings from nested structures."""
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, val in data.items():
            key_lower = str(key).lower()
            if key_lower in _SENSITIVE_KEYS:
                result[key] = "[REDACTED]"
            else:
                result[key] = redact_payload(val)
        return result
    if isinstance(data, list):
        return [redact_payload(item) for item in data]
    if isinstance(data, str):
        return redact_text(data)
    return data
