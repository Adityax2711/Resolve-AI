"""Authentication endpoints for ResolveAI operators."""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentUser, DbSession
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserProfile,
)
from app.services.auth_service import (
    authenticate_user,
    register_user,
    revoke_refresh_tokens,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    session: DbSession,
) -> TokenResponse:
    """Register a new user account (always assigned the 'analyst' role)."""
    try:
        user, access_token, refresh_token, expires_in = await register_user(
            session,
            email=str(payload.email),
            full_name=payload.full_name,
            password=payload.password,
        )
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    session: DbSession,
) -> TokenResponse:
    """Authenticate an operator user and issue a short-lived access + refresh token pair."""
    try:
        user, access_token, refresh_token, expires_in = await authenticate_user(
            session,
            email=str(payload.email),
            password=payload.password,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        ) from exc

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_tokens(
    payload: RefreshRequest,
    session: DbSession,
) -> TokenResponse:
    """Rotate a valid refresh token and issue a fresh access + refresh token pair."""
    try:
        user, access_token, refresh_token, expires_in = await rotate_refresh_token(
            session,
            raw_refresh_token=payload.refresh_token,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    payload: LogoutRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> LogoutResponse:
    """Revoke the current refresh token family or all active sessions."""
    revoked_count = await revoke_refresh_tokens(
        session,
        user=current_user,
        raw_refresh_token=payload.refresh_token,
        revoke_all_sessions=payload.revoke_all_sessions,
    )
    return LogoutResponse(revoked_count=revoked_count)


@router.get("/me", response_model=UserProfile)
async def get_me(current_user: CurrentUser) -> UserProfile:
    """Return the currently authenticated operator profile."""
    return UserProfile.model_validate(current_user)
