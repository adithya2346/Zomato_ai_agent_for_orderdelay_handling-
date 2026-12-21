"""Password hashing and JWT token primitives for Phase 8 authentication.

Passwords are always stored as Argon2id hashes; plaintext credentials are never
persisted. JWT access tokens are signed with ``HS256`` using the secret supplied
via the ``JWT_SECRET_KEY`` environment variable. Token operations fail fast with
``JWTConfigurationError`` when no secret is configured, so an empty or implicit
secret can never be used for signing or verification.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# PasswordHasher defaults to the Argon2id variant with secure parameters.
_password_hasher = PasswordHasher()


class JWTConfigurationError(RuntimeError):
    """Raised when JWT settings are missing or unsafe for signing/verification."""


def hash_password(password: str) -> str:
    """Return a salted Argon2id hash for the given plaintext password."""
    if not password:
        raise ValueError("password must be a non-empty string")
    return _password_hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Return True only if the plaintext password matches the stored Argon2id hash."""
    if not password or not hashed_password:
        return False
    try:
        return _password_hasher.verify(hashed_password, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _jwt_settings() -> tuple[str, str, int]:
    """Return validated (secret, algorithm, access_token_expire_minutes)."""
    settings = get_settings()
    secret = settings.jwt_secret_key.strip()
    if not secret:
        raise JWTConfigurationError(
            "JWT_SECRET_KEY is not configured. Set a strong secret in the environment."
        )
    return secret, settings.jwt_algorithm, settings.access_token_expire_minutes


def create_access_token(
    subject: str,
    role: str,
    *,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token for the given subject and role."""
    secret, algorithm, expire_minutes = _jwt_settings()
    now = datetime.now(UTC)
    if expires_delta is None:
        expires_delta = timedelta(minutes=expire_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token, returning its claims."""
    secret, algorithm, _ = _jwt_settings()
    return jwt.decode(token, secret, algorithms=[algorithm])
