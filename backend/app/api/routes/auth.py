"""Authentication endpoints (Phase 8.2): login and current-user retrieval."""

import uuid
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    JWTConfigurationError,
    create_access_token,
    decode_access_token,
    verify_password,
)
from app.models import User
from app.schemas.auth import AccessToken, AuthenticatedUser, LoginRequest

router = APIRouter(prefix="/auth", tags=["Authentication"])
DbSession = Annotated[AsyncSession, Depends(get_db)]
bearer_scheme = HTTPBearer(auto_error=False)

_INVALID_CREDENTIALS = "Invalid email or password"
_INVALID_TOKEN = "Invalid token"
_AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


def _unauthorized(detail: str) -> HTTPException:
    """Build a 401 response carrying the bearer challenge header."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=_AUTH_HEADERS
    )


@router.post(
    "/login",
    response_model=AccessToken,
    summary="Authenticate and obtain a JWT access token",
    responses={
        401: {"description": "Invalid email or password"},
        403: {"description": "User account is inactive"},
    },
)
async def login(payload: LoginRequest, session: DbSession) -> AccessToken:
    """Verify email/password credentials and return a signed JWT access token."""
    user = await session.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise _unauthorized(_INVALID_CREDENTIALS)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive"
        )
    try:
        token = create_access_token(subject=str(user.id), role=user.role)
    except JWTConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication is not configured",
        ) from exc
    return AccessToken(
        access_token=token,
        expires_in=get_settings().access_token_expire_minutes * 60,
    )


@router.get(
    "/me",
    response_model=AuthenticatedUser,
    summary="Return the currently authenticated user",
    responses={401: {"description": "Missing, invalid, or expired token"}},
)
async def read_current_user(
    session: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    """Validate the bearer token and return the authenticated user's details."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Not authenticated")
    try:
        claims = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Token has expired") from exc
    except JWTConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication is not configured",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized(_INVALID_TOKEN) from exc

    if claims.get("type") != "access":
        raise _unauthorized(_INVALID_TOKEN)
    try:
        user_id = uuid.UUID(str(claims.get("sub")))
    except (ValueError, TypeError) as exc:
        raise _unauthorized(_INVALID_TOKEN) from exc

    user = await session.get(User, user_id)
    if user is None:
        raise _unauthorized(_INVALID_TOKEN)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive"
        )
    return user
