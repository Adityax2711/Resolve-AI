"""Authentication endpoints for ResolveAI operators with HttpOnly refresh cookies."""

from typing import Annotated

from fastapi import APIRouter, Body, Cookie, HTTPException, Response, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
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

REFRESH_COOKIE_NAME = "resolveai_refresh_token"

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        path="/api/v1/auth",
        max_age=settings.jwt_refresh_token_expire_days * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    response: Response,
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

    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    response: Response,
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

    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_tokens(
    response: Response,
    session: DbSession,
    payload: Annotated[RefreshRequest | None, Body()] = None,
    cookie_refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> TokenResponse:
    """Rotate a valid refresh token (from body or HttpOnly cookie) and issue a new pair."""
    raw_token = (payload.refresh_token if payload else None) or cookie_refresh_token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token required",
        )

    try:
        user, access_token, refresh_token, expires_in = await rotate_refresh_token(
            session,
            raw_refresh_token=raw_token,
        )
    except AuthenticationError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=UserProfile.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    response: Response,
    current_user: CurrentUser,
    session: DbSession,
    payload: Annotated[LogoutRequest | None, Body()] = None,
    cookie_refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> LogoutResponse:
    """Revoke the current refresh token family or all active sessions and clear cookie."""
    raw_token = (payload.refresh_token if payload else None) or cookie_refresh_token
    revoke_all = payload.revoke_all_sessions if payload else False
    revoked_count = await revoke_refresh_tokens(
        session,
        user=current_user,
        raw_refresh_token=raw_token,
        revoke_all_sessions=revoke_all,
    )
    _clear_refresh_cookie(response)
    return LogoutResponse(revoked_count=revoked_count)


@router.get("/me", response_model=UserProfile)
async def get_me(current_user: CurrentUser) -> UserProfile:
    """Return the currently authenticated operator profile."""
    return UserProfile.model_validate(current_user)
