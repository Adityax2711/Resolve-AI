"""Authentication and operator user schemas."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

UserRoleLiteral = Literal["analyst", "reviewer", "senior_reviewer", "admin"]


class RegisterRequest(BaseModel):
    """Public registration payload (always creates an analyst account)."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    """Credentials payload for operator sign-in."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    """Refresh token rotation request (optional body when HttpOnly cookie is used)."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    """Logout request revoking refresh token or token family."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=16, max_length=512)
    revoke_all_sessions: bool = False


class UserProfile(BaseModel):
    """Authenticated operator profile."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None


class TokenResponse(BaseModel):
    """JWT access + refresh token response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class LogoutResponse(BaseModel):
    """Confirmation of refresh token revocation."""

    revoked_count: int
    status: str = "logged_out"


class UserRoleUpdateRequest(BaseModel):
    """Admin request to update a user's RBAC role."""

    model_config = ConfigDict(extra="forbid")

    role: UserRoleLiteral
    reason: str = Field(min_length=3, max_length=500)


class UserStatusUpdateRequest(BaseModel):
    """Admin request to activate or deactivate a user account."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool
    reason: str = Field(min_length=3, max_length=500)


class UserListResponse(BaseModel):
    """Paginated operator user list for administrators."""

    items: list[UserProfile]
    total: int
    limit: int
    offset: int
