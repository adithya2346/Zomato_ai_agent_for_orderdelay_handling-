"""Endpoint tests for Phase 8.2 JWT authentication (``/auth/login`` and ``/auth/me``).

These tests are hermetic: the ``get_db`` dependency is overridden with an
in-memory session double so no live database (or migration) is required, and the
cached settings singleton is given a test-only ``JWT_SECRET_KEY``.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import User

TEST_SECRET = "phase-8-2-test-secret-not-for-production"
LOGIN_URL = "/api/v1/auth/login"
ME_URL = "/api/v1/auth/me"
PASSWORD = "correct-horse-battery-staple"


def _make_user(
    *,
    email: str,
    password: str = PASSWORD,
    role: str = "operations",
    is_active: bool = True,
) -> User:
    """Build a transient User (no DB) with an explicit id/timestamps."""
    user = User(
        email=email,
        hashed_password=hash_password(password),
        role=role,
        is_active=is_active,
    )
    user.id = uuid.uuid4()
    user.created_at = datetime.now(UTC)
    user.updated_at = user.created_at
    return user


class _FakeSession:
    """Minimal async session double backed by a list of in-memory users."""

    def __init__(self, users: list[User]) -> None:
        self._users = users

    async def scalar(self, statement):
        email = None
        whereclause = getattr(statement, "whereclause", None)
        if whereclause is not None and hasattr(whereclause, "right"):
            email = getattr(whereclause.right, "value", None)
        return next((user for user in self._users if user.email == email), None)

    async def get(self, model, ident):
        return next((user for user in self._users if user.id == ident), None)


@pytest.fixture(autouse=True)
def _jwt_secret(monkeypatch: pytest.MonkeyPatch):
    """Provide a deterministic JWT secret for token signing/verification."""
    monkeypatch.setattr(get_settings(), "jwt_secret_key", TEST_SECRET)
    yield


@pytest.fixture
def client_factory():
    """Yield a factory that builds an AsyncClient bound to a fake session."""

    def _factory(users: list[User]) -> AsyncClient:
        async def _override_get_db():
            yield _FakeSession(users)

        app.dependency_overrides[get_db] = _override_get_db
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    yield _factory
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_login_success_returns_signed_token(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test", role="admin")
    async with client_factory([user]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": user.email, "password": PASSWORD}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().access_token_expire_minutes * 60
    claims = jwt.decode(body["access_token"], TEST_SECRET, algorithms=["HS256"])
    assert claims["sub"] == str(user.id)
    assert claims["role"] == "admin"
    assert claims["type"] == "access"
    assert "exp" in claims and "iat" in claims


@pytest.mark.asyncio
async def test_login_incorrect_password_returns_401(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    async with client_factory([user]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": user.email, "password": "wrong-password"}
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_login_unknown_email_returns_401(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": "nobody@orderpulse.test", "password": PASSWORD}
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_login_inactive_user_returns_403(client_factory) -> None:
    user = _make_user(email="suspended@orderpulse.test", is_active=False)
    async with client_factory([user]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": user.email, "password": PASSWORD}
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "User account is inactive"


@pytest.mark.asyncio
async def test_login_without_configured_secret_returns_500(
    client_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "jwt_secret_key", "")
    user = _make_user(email="ops@orderpulse.test")
    async with client_factory([user]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": user.email, "password": PASSWORD}
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Authentication is not configured"


@pytest.mark.asyncio
async def test_login_rejects_blank_email(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.post(LOGIN_URL, json={"email": "", "password": PASSWORD})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_me_valid_token_returns_user(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test", role="operations")
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(user.id)
    assert body["email"] == user.email
    assert body["role"] == "operations"
    assert body["is_active"] is True
    assert "hashed_password" not in body
    assert "password" not in body


@pytest.mark.asyncio
async def test_me_invalid_token_returns_401(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    async with client_factory([user]) as client:
        response = await client.get(
            ME_URL, headers={"Authorization": "Bearer not-a-valid-token"}
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_me_token_signed_with_wrong_secret_returns_401(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    forged = jwt.encode(
        {"sub": str(user.id), "role": user.role, "type": "access"},
        "a-completely-different-secret-value-32bytes+",
        algorithm="HS256",
    )
    async with client_factory([user]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {forged}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_me_expired_token_returns_401(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    expired = create_access_token(
        subject=str(user.id), role=user.role, expires_delta=timedelta(seconds=-1)
    )
    async with client_factory([user]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {expired}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Token has expired"


@pytest.mark.asyncio
async def test_me_missing_authorization_header_returns_401(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    async with client_factory([user]) as client:
        response = await client.get(ME_URL)

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_me_unknown_subject_returns_401(client_factory) -> None:
    token = create_access_token(subject=str(uuid.uuid4()), role="operations")
    async with client_factory([]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_me_rejects_non_access_token_type(client_factory) -> None:
    user = _make_user(email="ops@orderpulse.test")
    refresh = jwt.encode(
        {"sub": str(user.id), "role": user.role, "type": "refresh"},
        TEST_SECRET,
        algorithm="HS256",
    )
    async with client_factory([user]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {refresh}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_me_inactive_user_returns_403(client_factory) -> None:
    user = _make_user(email="suspended@orderpulse.test", is_active=False)
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.get(ME_URL, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json()["detail"] == "User account is inactive"
