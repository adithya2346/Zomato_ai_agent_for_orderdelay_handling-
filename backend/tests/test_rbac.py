"""Phase 8.3 RBAC tests: authentication dependencies, role enforcement, and wiring.

Two complementary layers are exercised:

* **Dependency unit tests** call ``get_current_user`` / ``require_*`` directly to
  cover the full token and role matrix (missing/invalid/expired tokens, inactive
  accounts, and admin vs. operations vs. unexpected roles).
* **Endpoint integration tests** drive the real FastAPI app to prove each route is
  wired to the correct dependency and that authorization resolves the *database*
  role (not the JWT ``role`` claim).

All tests are hermetic: ``get_db`` is overridden with an in-memory session double
and the cached settings singleton receives a test-only ``JWT_SECRET_KEY``, so no
live database or migration is required.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import (
    get_current_user,
    require_admin,
    require_authenticated_user,
    require_operations,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token
from app.main import app
from app.models import User

TEST_SECRET = "phase-8-3-rbac-test-secret-not-for-production"
OTHER_SECRET = "phase-8-3-rbac-forged-secret-value-32bytes++"

ORDERS_URL = "/api/v1/orders"
POLICY_URL = "/api/v1/policies/1"
ESCALATION_DECIDE_URL = "/api/v1/escalations/999/decide"
HEALTH_URL = "/api/v1/health"
LOGIN_URL = "/api/v1/auth/login"


def _make_user(role: str = "admin", *, is_active: bool = True) -> User:
    """Build a transient (un-persisted) User with an explicit id/timestamps."""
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


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeSession:
    """Async session double: resolves users by primary key, else returns None."""

    def __init__(self, users: list[User] | None = None) -> None:
        self._users = users or []

    async def get(self, model, ident):
        return next((user for user in self._users if user.id == ident), None)

    async def scalar(self, statement):
        return None


@pytest.fixture(autouse=True)
def _jwt_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Provide a deterministic JWT secret for signing and verification."""
    monkeypatch.setattr(get_settings(), "jwt_secret_key", TEST_SECRET)
    yield


@pytest.fixture
def client_factory() -> Iterator:
    """Yield a factory building an AsyncClient bound to an in-memory user store."""

    def _factory(users: list[User] | None = None) -> AsyncClient:
        async def _override_get_db():
            yield _FakeSession(users)

        app.dependency_overrides[get_db] = _override_get_db
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    yield _factory
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# get_current_user: token validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_current_user_missing_credentials_returns_401() -> None:
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=None)

    assert exc.value.status_code == 401
    assert exc.value.detail == "Not authenticated"
    assert exc.value.headers == {"WWW-Authenticate": "Bearer"}


@pytest.mark.asyncio
async def test_get_current_user_blank_token_returns_401() -> None:
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials(""))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Not authenticated"


@pytest.mark.asyncio
async def test_get_current_user_malformed_token_returns_401() -> None:
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials("not-a-jwt"))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


@pytest.mark.asyncio
async def test_get_current_user_token_signed_with_wrong_secret_returns_401() -> None:
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "admin", "type": "access"},
        OTHER_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials(forged))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


@pytest.mark.asyncio
async def test_get_current_user_expired_token_returns_401() -> None:
    expired = create_access_token(
        subject=str(uuid.uuid4()), role="admin", expires_delta=timedelta(seconds=-1)
    )
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials(expired))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Token has expired"


@pytest.mark.asyncio
async def test_get_current_user_rejects_non_access_token_type() -> None:
    refresh = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "admin", "type": "refresh"},
        TEST_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials(refresh))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


@pytest.mark.asyncio
async def test_get_current_user_rejects_non_uuid_subject() -> None:
    token = create_access_token(subject="not-a-uuid", role="admin")
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession(), credentials=_credentials(token))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


@pytest.mark.asyncio
async def test_get_current_user_unknown_subject_returns_401() -> None:
    token = create_access_token(subject=str(uuid.uuid4()), role="admin")
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession([]), credentials=_credentials(token))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid token"


@pytest.mark.asyncio
async def test_get_current_user_inactive_account_returns_403() -> None:
    user = _make_user("operations", is_active=False)
    token = create_access_token(subject=str(user.id), role=user.role)
    with pytest.raises(HTTPException) as exc:
        await get_current_user(session=_FakeSession([user]), credentials=_credentials(token))

    assert exc.value.status_code == 403
    assert exc.value.detail == "User account is inactive"


@pytest.mark.asyncio
async def test_get_current_user_valid_token_returns_database_user() -> None:
    user = _make_user("operations")
    token = create_access_token(subject=str(user.id), role=user.role)
    resolved = await get_current_user(
        session=_FakeSession([user]), credentials=_credentials(token)
    )

    assert resolved is user


# ---------------------------------------------------------------------------
# require_* : role enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_require_authenticated_user_passes_any_role() -> None:
    user = _make_user("operations")
    assert await require_authenticated_user(user) is user


@pytest.mark.asyncio
async def test_require_admin_allows_admin() -> None:
    user = _make_user("admin")
    assert await require_admin(user) is user


@pytest.mark.asyncio
async def test_require_admin_denies_operations() -> None:
    with pytest.raises(HTTPException) as exc:
        await require_admin(_make_user("operations"))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Administrator privileges required"


@pytest.mark.asyncio
async def test_require_admin_denies_unexpected_role() -> None:
    with pytest.raises(HTTPException) as exc:
        await require_admin(SimpleNamespace(role="viewer", is_active=True))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Administrator privileges required"


@pytest.mark.asyncio
async def test_require_operations_allows_operations() -> None:
    user = _make_user("operations")
    assert await require_operations(user) is user


@pytest.mark.asyncio
async def test_require_operations_allows_admin_superset() -> None:
    user = _make_user("admin")
    assert await require_operations(user) is user


@pytest.mark.asyncio
async def test_require_operations_denies_unexpected_role() -> None:
    with pytest.raises(HTTPException) as exc:
        await require_operations(SimpleNamespace(role="viewer", is_active=True))

    assert exc.value.status_code == 403
    assert exc.value.detail == "Operations privileges required"


# ---------------------------------------------------------------------------
# Endpoint wiring: authentication
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_protected_endpoint_missing_token_returns_401(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.get(ORDERS_URL)

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_protected_endpoint_invalid_token_returns_401(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.get(ORDERS_URL, headers=_bearer("not-a-valid-token"))

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_protected_endpoint_expired_token_returns_401(client_factory) -> None:
    expired = create_access_token(
        subject=str(uuid.uuid4()), role="admin", expires_delta=timedelta(seconds=-1)
    )
    async with client_factory([]) as client:
        response = await client.get(ORDERS_URL, headers=_bearer(expired))

    assert response.status_code == 401
    assert response.json()["detail"] == "Token has expired"


@pytest.mark.asyncio
async def test_protected_endpoint_unknown_user_returns_401(client_factory) -> None:
    token = create_access_token(subject=str(uuid.uuid4()), role="admin")
    async with client_factory([]) as client:
        response = await client.get(ORDERS_URL, headers=_bearer(token))

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_protected_endpoint_inactive_user_returns_403(client_factory) -> None:
    user = _make_user("operations", is_active=False)
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.get(ORDERS_URL, headers=_bearer(token))

    assert response.status_code == 403
    assert response.json()["detail"] == "User account is inactive"


# ---------------------------------------------------------------------------
# Endpoint wiring: role enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_only_endpoint_denies_operations_returns_403(client_factory) -> None:
    user = _make_user("operations")
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.put(POLICY_URL, headers=_bearer(token), json={})

    assert response.status_code == 403
    assert response.json()["detail"] == "Administrator privileges required"


@pytest.mark.asyncio
async def test_admin_only_endpoint_allows_admin(client_factory) -> None:
    user = _make_user("admin")
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.put(POLICY_URL, headers=_bearer(token), json={})

    # RBAC passed; handler reached and reports the (absent) policy as 404.
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_operations_endpoint_allows_operations(client_factory) -> None:
    user = _make_user("operations")
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.post(
            ESCALATION_DECIDE_URL,
            headers=_bearer(token),
            json={"decision": "approved"},
        )

    # RBAC passed; handler reached and reports the (absent) escalation as 404.
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_operations_endpoint_allows_admin(client_factory) -> None:
    user = _make_user("admin")
    token = create_access_token(subject=str(user.id), role=user.role)
    async with client_factory([user]) as client:
        response = await client.post(
            ESCALATION_DECIDE_URL,
            headers=_bearer(token),
            json={"decision": "approved"},
        )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Endpoint wiring: authorization uses the database role, not token claims
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_route_uses_database_role_over_token_claim(client_factory) -> None:
    """A token claiming ``admin`` cannot act as admin if the DB role is ``operations``."""
    user = _make_user("operations")
    forged_claim_token = create_access_token(subject=str(user.id), role="admin")
    async with client_factory([user]) as client:
        response = await client.put(
            POLICY_URL, headers=_bearer(forged_claim_token), json={}
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "Administrator privileges required"


@pytest.mark.asyncio
async def test_admin_route_grants_access_from_database_role(client_factory) -> None:
    """A token claiming ``operations`` still acts as admin when the DB role is ``admin``."""
    user = _make_user("admin")
    understated_claim_token = create_access_token(subject=str(user.id), role="operations")
    async with client_factory([user]) as client:
        response = await client.put(
            POLICY_URL, headers=_bearer(understated_claim_token), json={}
        )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Public endpoints remain unauthenticated
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_health_endpoint_is_public(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.get(HEALTH_URL)

    # No auth gate: never 401/403 regardless of database reachability.
    assert response.status_code not in (401, 403)


@pytest.mark.asyncio
async def test_login_endpoint_is_public(client_factory) -> None:
    async with client_factory([]) as client:
        response = await client.post(
            LOGIN_URL, json={"email": "nobody@orderpulse.test", "password": "whatever"}
        )

    # Reached the login handler (no bearer token required) and rejected the credentials.
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
