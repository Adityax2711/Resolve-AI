"""Typed domain exceptions for ResolveAI."""


class ResolveAIError(Exception):
    """Base application exception."""


class AuthenticationError(ResolveAIError):
    """Raised when credentials or tokens are invalid."""


class AuthorizationError(ResolveAIError):
    """Raised when an actor lacks permission for an operation."""


class AuditIntegrityError(ResolveAIError):
    """Raised when audit log hash verification detects tampering."""


class EntityNotFoundError(ResolveAIError):
    """Raised when a requested domain entity does not exist."""


class LLMProviderError(ResolveAIError):
    """Raised when an LLM provider request fails, times out, or is misconfigured."""


class LLMOutputValidationError(LLMProviderError):
    """Raised when an LLM response fails Pydantic schema validation."""


class RefundAuthorizationError(ResolveAIError):
    """Raised when deterministic authorization rules deny or block a refund."""


class DuplicateIdempotencyError(ResolveAIError):
    """Raised when an idempotency key conflict occurs."""


class WorkflowTransitionError(ResolveAIError):
    """Raised when an invalid workflow state transition is attempted."""
