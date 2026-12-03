"""Authentication endpoints for ResolveAI operators."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.security import create_access_token, verify_password
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserProfile
from app.services.audit_service import append_audit_log

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    session: DbSession,
) -> TokenResponse:
    """Authenticate an operator user and issue a JWT bearer token."""
    user = await session.scalar(
        select(User).where(User.email == payload.email.lower(), User.is_active.is_(True))
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(subject=str(user.id), role=user.role, email=user.email)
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

    return TokenResponse(
        access_token=token,
        user=UserProfile.model_validate(user),
    )


@router.get("/me", response_model=UserProfile)
async def get_me(current_user: CurrentUser) -> UserProfile:
    """Return the currently authenticated operator profile."""
    return UserProfile.model_validate(current_user)
