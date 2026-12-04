"""Administrative endpoints for operator user and RBAC role management."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import DbSession, require_permission
from app.core.exceptions import AuthorizationError, EntityNotFoundError
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.auth import (
    UserListResponse,
    UserProfile,
    UserRoleUpdateRequest,
    UserStatusUpdateRequest,
)
from app.services.auth_service import list_users, update_user_role, update_user_status

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=UserListResponse)
async def get_admin_users(
    _admin_user: Annotated[User, Depends(require_permission(Permission.ADMIN_USERS_READ))],
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> UserListResponse:
    """List operator accounts (admin only)."""
    users, total = await list_users(session, limit=limit, offset=offset)
    return UserListResponse(
        items=[UserProfile.model_validate(u) for u in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch("/users/{user_id}/role", response_model=UserProfile)
async def change_user_role(
    user_id: uuid.UUID,
    payload: UserRoleUpdateRequest,
    admin_user: Annotated[User, Depends(require_permission(Permission.ADMIN_USERS_MANAGE))],
    session: DbSession,
) -> UserProfile:
    """Update an operator's role (admin only; cannot modify own role)."""
    try:
        updated = await update_user_role(
            session,
            admin_user=admin_user,
            target_user_id=user_id,
            new_role=payload.role,
            reason=payload.reason,
        )
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UserProfile.model_validate(updated)


@router.patch("/users/{user_id}/status", response_model=UserProfile)
async def change_user_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdateRequest,
    admin_user: Annotated[User, Depends(require_permission(Permission.ADMIN_USERS_MANAGE))],
    session: DbSession,
) -> UserProfile:
    """Activate or deactivate an operator account (admin only)."""
    try:
        updated = await update_user_status(
            session,
            admin_user=admin_user,
            target_user_id=user_id,
            is_active=payload.is_active,
            reason=payload.reason,
        )
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UserProfile.model_validate(updated)
