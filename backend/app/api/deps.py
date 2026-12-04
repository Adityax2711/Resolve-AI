"""Shared FastAPI dependencies for DB sessions, authentication, and RBAC."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, cast

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.permissions import Permission, has_permission
from app.core.security import decode_access_token, role_has_permission
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)
VALID_OPERATOR_ROLES = frozenset({"analyst", "reviewer", "senior_reviewer", "admin"})


def get_redis(request: Request) -> Redis:
    """Return application-scoped Redis client from FastAPI state."""
    return cast(Redis, request.app.state.redis)


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    """Validate Bearer JWT when present, or resolve active operator role when login is disabled."""
    if credentials is None or not credentials.credentials:
        if get_settings().auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        requested_role = (request.headers.get("X-Operator-Role") or "admin").strip().lower()
        if requested_role not in VALID_OPERATOR_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid operator role",
            )
        user = await session.scalar(
            select(User)
            .where(User.role == requested_role, User.is_active.is_(True))
            .order_by(User.created_at.asc())
            .limit(1)
        )
        if user is None:
            user = await session.scalar(
                select(User)
                .where(User.is_active.is_(True))
                .order_by(User.created_at.asc())
                .limit(1)
            )
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No active operator account available",
            )
        return user

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    user = await session.scalar(
        select(User).where(User.id == user_id, User.is_active.is_(True))
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found or inactive",
        )
    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Ensure the authenticated user account is active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return current_user


require_authenticated_user = get_current_active_user


def require_role(minimum_role: str) -> Callable[[User], Awaitable[User]]:
    """Dependency factory enforcing RBAC minimum role hierarchy."""

    async def _role_guard(
        current_user: Annotated[User, Depends(get_current_active_user)],
    ) -> User:
        if not role_has_permission(current_user.role, minimum_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{minimum_role}' or higher required",
            )
        return current_user

    return _role_guard


def require_permission(permission: Permission) -> Callable[[User], Awaitable[User]]:
    """Dependency factory enforcing explicit permission checks (deny by default)."""

    async def _permission_guard(
        current_user: Annotated[User, Depends(get_current_active_user)],
    ) -> User:
        if not has_permission(current_user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission '{permission.value}'",
            )
        return current_user

    return _permission_guard


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentUser = Annotated[User, Depends(get_current_active_user)]
AnalystUser = Annotated[User, Depends(require_role("analyst"))]
ReviewerUser = Annotated[User, Depends(require_role("reviewer"))]
SeniorReviewerUser = Annotated[User, Depends(require_role("senior_reviewer"))]
AdminUser = Annotated[User, Depends(require_role("admin"))]
