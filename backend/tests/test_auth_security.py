import pytest
from sqlalchemy import CheckConstraint

from app.core.security import hash_password, verify_password
from app.models import User
from app.models.user import USER_ROLES

PLAINTEXT = "correct-horse-battery-staple"


def test_hash_password_returns_argon2id_hash() -> None:
    hashed = hash_password(PLAINTEXT)
    assert hashed != PLAINTEXT
    assert hashed.startswith("$argon2id$")


def test_hash_password_is_salted() -> None:
    assert hash_password(PLAINTEXT) != hash_password(PLAINTEXT)


def test_verify_password_accepts_correct_password() -> None:
    hashed = hash_password(PLAINTEXT)
    assert verify_password(PLAINTEXT, hashed) is True


def test_verify_password_rejects_incorrect_password() -> None:
    hashed = hash_password(PLAINTEXT)
    assert verify_password("wrong-password", hashed) is False


def test_verify_password_rejects_malformed_hash() -> None:
    assert verify_password(PLAINTEXT, "not-a-valid-hash") is False


def test_hash_password_rejects_empty_password() -> None:
    with pytest.raises(ValueError):
        hash_password("")


@pytest.mark.parametrize("role", USER_ROLES)
def test_user_model_accepts_valid_roles(role: str) -> None:
    user = User(email=f"{role}@example.com", hashed_password="x", role=role)
    assert user.role == role


def test_user_model_rejects_invalid_role() -> None:
    with pytest.raises(ValueError):
        User(email="invalid@example.com", hashed_password="x", role="superuser")


def test_user_table_defines_role_check_constraint() -> None:
    checks = [
        constraint
        for constraint in User.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert any("role IN ('admin', 'operations')" in str(c.sqltext) for c in checks)


def test_user_table_email_index_is_unique() -> None:
    indexes = {index.name: index for index in User.__table__.indexes}
    assert "ix_users_email" in indexes
    assert indexes["ix_users_email"].unique is True
