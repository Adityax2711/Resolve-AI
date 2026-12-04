"""Authentication, refresh token rotation/revocation, and admin user management."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, AuthorizationError, EntityNotFoundError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services.audit_service import append_audit_log


async def _issue_token_pair(
    session: AsyncSession,
    *,
    user: User,
    family_id: uuid.UUID | None = None,
    replaces_token: RefreshToken | None = None,
) -> tuple[str, str, int]:
    """Create a short-lived JWT access token and persist a hashed refresh token."""
    settings = get_settings()
    access_token = create_access_token(
        subject=str(user.id),
        role=user.role,
        email=user.email,
    )
    raw_refresh = generate_refresh_token()
    now = datetime.now(UTC)
    new_token = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        family_id=family_id or uuid.uuid4(),
        expires_at=now + timedelta(days=settings.jwt_refresh_token_expire_days),
    )
    session.add(new_token)
    await session.flush()

    if replaces_token is not None:
        replaces_token.revoked_at = now
        replaces_token.replaced_by_id = new_token.id

    expires_in_seconds = settings.jwt_access_token_expire_minutes * 60
    return access_token, raw_refresh, expires_in_seconds


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    full_name: str,
    password: str,
) -> tuple[User, str, str, int]:
    """Register a new user. Always assigns 'analyst' role regardless of caller input."""
    settings = get_settings()
    if not settings.allow_self_registration:
        raise AuthorizationError("Self-registration is currently disabled.")

    normalized_email = email.strip().lower()
    existing = await session.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise AuthenticationError("An account with this email already exists.")

    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        role="analyst",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    access_token, raw_refresh, expires_in = await _issue_token_pair(session, user=user)
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(user.id),
        action="USER_REGISTERED",
        resource_type="user",
        resource_id=str(user.id),
        details={"email": user.email, "role": user.role},
    )
    await session.commit()
    await session.refresh(user)
    return user, access_token, raw_refresh, expires_in


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
) -> tuple[User, str, str, int]:
    """Verify credentials for an active user and issue access + refresh token pair."""
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password")

    access_token, raw_refresh, expires_in = await _issue_token_pair(session, user=user)
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(user.id),
        action="OPERATOR_LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        details={"email": user.email, "role": user.role},
    )
    await session.commit()
    return user, access_token, raw_refresh, expires_in


async def rotate_refresh_token(
    session: AsyncSession,
    *,
    raw_refresh_token: str,
) -> tuple[User, str, str, int]:
    """Validate and rotate a refresh token, revoking the token family on reuse."""
    token_hash = hash_refresh_token(raw_refresh_token)
    stored = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if stored is None:
        raise AuthenticationError("Invalid refresh token")

    now = datetime.now(UTC)
    if stored.revoked_at is not None:
        # Refresh token reuse detected: revoke entire family immediately.
        await session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == stored.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await append_audit_log(
            session,
            actor_type="system",
            actor_id="auth_service",
            action="TOKEN_REUSE_DETECTED",
            resource_type="refresh_token",
            resource_id=str(stored.id),
            details={"user_id": str(stored.user_id), "family_id": str(stored.family_id)},
        )
        await session.commit()
        raise AuthenticationError("Refresh token has been revoked")

    expires_utc = (
        stored.expires_at.replace(tzinfo=UTC)
        if stored.expires_at.tzinfo is None
        else stored.expires_at
    )
    if expires_utc <= now:
        stored.revoked_at = now
        await session.commit()
        raise AuthenticationError("Refresh token has expired")

    user = await session.scalar(select(User).where(User.id == stored.user_id))
    if user is None or not user.is_active:
        stored.revoked_at = now
        await session.commit()
        raise AuthenticationError("User account is inactive or missing")

    access_token, new_raw_refresh, expires_in = await _issue_token_pair(
        session,
        user=user,
        family_id=stored.family_id,
        replaces_token=stored,
    )
    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(user.id),
        action="TOKEN_REFRESHED",
        resource_type="user",
        resource_id=str(user.id),
        details={"family_id": str(stored.family_id)},
    )
    await session.commit()
    return user, access_token, new_raw_refresh, expires_in


async def revoke_refresh_tokens(
    session: AsyncSession,
    *,
    user: User,
    raw_refresh_token: str | None = None,
    revoke_all_sessions: bool = False,
) -> int:
    """Revoke a specific refresh token family or all active tokens for the user."""
    now = datetime.now(UTC)
    revoked_count = 0

    if revoke_all_sessions or not raw_refresh_token:
        result = await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        revoked_count = int(getattr(result, "rowcount", 0) or 0)
    else:
        token_hash = hash_refresh_token(raw_refresh_token)
        stored = await session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == token_hash,
                RefreshToken.user_id == user.id,
            )
        )
        if stored is not None:
            result = await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == stored.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            revoked_count = int(getattr(result, "rowcount", 0) or 0)

    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(user.id),
        action="USER_LOGOUT",
        resource_type="user",
        resource_id=str(user.id),
        details={"revoked_count": revoked_count, "revoke_all": revoke_all_sessions},
    )
    await session.commit()
    return revoked_count


async def list_users(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[User], int]:
    """List operator users for administrative management."""
    total = int((await session.scalar(select(func.count(User.id)))) or 0)
    rows = (
        await session.execute(
            select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def update_user_role(
    session: AsyncSession,
    *,
    admin_user: User,
    target_user_id: uuid.UUID,
    new_role: str,
    reason: str,
) -> User:
    """Update a user's RBAC role. Prevents admins from changing their own role."""
    if admin_user.id == target_user_id:
        raise AuthorizationError("Administrators cannot modify their own role.")

    target = await session.scalar(select(User).where(User.id == target_user_id).with_for_update())
    if target is None:
        raise EntityNotFoundError(f"User {target_user_id} not found.")

    previous_role = target.role
    target.role = new_role

    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(admin_user.id),
        action="USER_ROLE_CHANGED",
        resource_type="user",
        resource_id=str(target.id),
        details={
            "previous_role": previous_role,
            "new_role": new_role,
            "reason": reason,
        },
    )
    await session.commit()
    await session.refresh(target)
    return target


async def update_user_status(
    session: AsyncSession,
    *,
    admin_user: User,
    target_user_id: uuid.UUID,
    is_active: bool,
    reason: str,
) -> User:
    """Activate or deactivate a user account and revoke active refresh tokens if deactivated."""
    if admin_user.id == target_user_id and not is_active:
        raise AuthorizationError("Administrators cannot deactivate their own account.")

    target = await session.scalar(select(User).where(User.id == target_user_id).with_for_update())
    if target is None:
        raise EntityNotFoundError(f"User {target_user_id} not found.")

    previous_active = target.is_active
    target.is_active = is_active

    if not is_active:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    await append_audit_log(
        session,
        actor_type="human",
        actor_id=str(admin_user.id),
        action="USER_STATUS_CHANGED",
        resource_type="user",
        resource_id=str(target.id),
        details={
            "previous_is_active": previous_active,
            "new_is_active": is_active,
            "reason": reason,
        },
    )
    await session.commit()
    await session.refresh(target)
    return target
