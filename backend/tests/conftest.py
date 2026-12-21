"""Shared pytest fixtures for backend tests.

Phase 8.3 protects operational endpoints with RBAC. The integration tests that
exercise those endpoints predate authentication, so ``auth_override`` swaps the
``get_current_user`` dependency for a pre-authorized in-memory admin. Modules that
drive the auth layer directly (e.g. RBAC negative tests) must NOT request it.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from app.api.dependencies import get_current_user
from app.main import app
from app.models import User


def build_test_user(role: str = "admin", *, is_active: bool = True) -> User:
    """Construct a transient (un-persisted) User with explicit id/timestamps."""
    user = User(
        email=f"{role}-{uuid.uuid4().hex[:8]}@orderpulse.test",
        hashed_password="not-a-real-hash",
        role=role,
        is_active=is_active,
    )
    user.id = uuid.uuid4()
    user.created_at = datetime.now(UTC)
    user.updated_at = user.created_at
    return user


@pytest.fixture
def auth_override() -> Iterator[User]:
    """Authenticate every request in the test as a pre-authorized admin."""
    admin = build_test_user("admin")
    sentinel = object()
    previous = app.dependency_overrides.get(get_current_user, sentinel)
    app.dependency_overrides[get_current_user] = lambda: admin
    yield admin
    if previous is sentinel:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous
