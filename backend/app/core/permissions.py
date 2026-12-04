"""Granular RBAC permissions and documented role-permission matrix."""

from enum import StrEnum


class Permission(StrEnum):
    """Named capabilities enforced on backend API endpoints."""

    CASE_READ = "case:read"
    CASE_INVESTIGATE = "case:investigate"
    CASE_RETRY = "case:retry"
    CASE_EVENTS_READ = "case:events:read"
    POLICY_READ = "policy:read"

    REVIEW_QUEUE_READ = "review:queue:read"
    REVIEW_ASSIGN = "review:assign"
    REVIEW_DECIDE = "review:decide"
    REVIEW_REQUEST_INFO = "review:request_info"
    REVIEW_ESCALATE = "review:escalate"
    REVIEW_SENIOR_DECIDE = "review:senior_decide"

    ANALYTICS_READ = "analytics:read"
    ANALYTICS_ADMIN_READ = "analytics:admin:read"
    AUDIT_READ = "audit:read"

    ADMIN_USERS_READ = "admin:users:read"
    ADMIN_USERS_MANAGE = "admin:users:manage"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "analyst": frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_INVESTIGATE,
            Permission.CASE_RETRY,
            Permission.CASE_EVENTS_READ,
            Permission.POLICY_READ,
            Permission.ANALYTICS_READ,
        }
    ),
    "reviewer": frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_INVESTIGATE,
            Permission.CASE_RETRY,
            Permission.CASE_EVENTS_READ,
            Permission.POLICY_READ,
            Permission.REVIEW_QUEUE_READ,
            Permission.REVIEW_ASSIGN,
            Permission.REVIEW_DECIDE,
            Permission.REVIEW_REQUEST_INFO,
            Permission.REVIEW_ESCALATE,
            Permission.ANALYTICS_READ,
        }
    ),
    "senior_reviewer": frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_INVESTIGATE,
            Permission.CASE_RETRY,
            Permission.CASE_EVENTS_READ,
            Permission.POLICY_READ,
            Permission.REVIEW_QUEUE_READ,
            Permission.REVIEW_ASSIGN,
            Permission.REVIEW_DECIDE,
            Permission.REVIEW_REQUEST_INFO,
            Permission.REVIEW_ESCALATE,
            Permission.REVIEW_SENIOR_DECIDE,
            Permission.ANALYTICS_READ,
            Permission.AUDIT_READ,
        }
    ),
    "admin": frozenset(Permission),
}


def has_permission(user_role: str, permission: Permission) -> bool:
    """Return True if user_role grants the requested permission (deny by default)."""
    return permission in ROLE_PERMISSIONS.get(user_role, frozenset())
