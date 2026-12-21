"""Password hashing primitives for Phase 8 authentication.

Passwords are always stored as Argon2id hashes; plaintext credentials are never
persisted. JWT token helpers are intentionally out of scope for Phase 8.1 and
will build on the settings defined in ``app.core.config``.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# PasswordHasher defaults to the Argon2id variant with secure parameters.
_password_hasher = PasswordHasher()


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
