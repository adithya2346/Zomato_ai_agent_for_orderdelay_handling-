"""Reusable authentication and authorization dependencies (Phase 8.3 RBAC).

Every protected route resolves the caller from the ``Authorization: Bearer`` header,
verifies the JWT, and reloads the user from the database so that access decisions
always reflect the *current* persisted role and active flag (never the token claims
alone). Missing/invalid/expired tokens yield ``401``; authenticated users who lack
the required role yield ``403``.
"""

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import JWTConfigurationError, decode_access_token
from app.models import User

ADMIN_ROLE = "admin"
OPERATIONS_ROLE = "operations"

bearer_scheme = HTTPBearer(auto_error=False)

_AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}
_INVALID_TOKEN = "Invalid token"


def _unauthorized(detail: str) -> HTTPException:
    """Build a 401 response carrying the bearer challenge header."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=_AUTH_HEADERS
    )


async def get_current_user(
    session: Annotated[AsyncSession, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    """Validate the bearer token and return the active database user.

    Raises ``401`` when the token is missing, malformed, expired, or references an
    unknown user, and ``403`` when the resolved account has been deactivated.
    """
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


async def require_authenticated_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Allow any authenticated, active user regardless of role."""
    return user


async def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    """Allow administrators only (administrative configuration and user management)."""
    if user.role != ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required",
        )
    return user


async def require_operations(user: Annotated[User, Depends(get_current_user)]) -> User:
    """Allow operational roles (``operations`` and ``admin``, which is a superset)."""
    if user.role not in {ADMIN_ROLE, OPERATIONS_ROLE}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operations privileges required",
        )
    return user
