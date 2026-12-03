"""Typed domain exceptions for ResolveAI."""


class ResolveAIError(Exception):
    """Base application exception."""


class AuthenticationError(ResolveAIError):
    """Raised when credentials or tokens are invalid."""


class AuthorizationError(ResolveAIError):
    """Raised when an actor lacks permission for an operation."""


class AuditIntegrityError(ResolveAIError):
    """Raised when audit log hash verification detects tampering."""
