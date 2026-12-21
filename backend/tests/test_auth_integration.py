"""Phase 8.5 authentication integration tests against the live PostgreSQL database.

Where the Phase 8.2/8.3 suites are hermetic (in-memory session doubles), these tests
exercise the full path end to end: a real row is written to the ``users`` table,
``POST /auth/login`` verifies its Argon2id hash and issues a signed JWT, and that token
then authorizes protected endpoints. Authorization is always resolved from the persisted
row, so role/active changes take effect on the next request without re-issuing a token.

These tests need a running PostgreSQL with migration ``0004_phase8_users_and_rbac``
applied (same prerequisite as ``test_health_and_db.py``). Every created row is deleted on
teardown, and no request dependency is overridden, so real authentication is exercised.
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import timedelta

import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, update

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import User

TEST_SECRET = "phase-8-5-integration-secret-not-for-production"
OTHER_SECRET = "phase-8-5-forged-secret-value-32bytes++++"
PASSWORD = "correct-horse-battery-staple"

LOGIN_URL = "/api/v1/auth/login"
ME_URL = "/api/v1/auth/me"
ORDERS_URL = "/api/v1/orders"
POLICIES_URL = "/api/v1/policies"

CreateUser = Callable[..., Awaitable[User]]


@pytest.fixture(autouse=True)
def _jwt_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Sign and verify with a deterministic, test-only secret."""
    monkeypatch.setattr(get_settings(), "jwt_secret_key", TEST_SECRET)
    yield


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """ASGI client with no dependency overrides, so requests hit the real database."""
    app.dependency_overrides.clear()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest_asyncio.fixture
async def create_user() -> AsyncIterator[CreateUser]:
    """Persist real ``users`` rows and delete them after the test."""
    created: list[uuid.UUID] = []

    async def _create(
        *,
        role: str = "operations",
        password: str = PASSWORD,
        is_active: bool = True,
        email: str | None = None,
    ) -> User:
        user = User(
            email=email or f"itest-{uuid.uuid4().hex[:10]}@orderpulse.test",
            hashed_password=hash_password(password),
            role=role,
            is_active=is_active,
        )
        async with AsyncSessionLocal() as session:
            session.add(user)
            await session.commit()
            await session.refresh(user)
        created.append(user.id)
        return user

    yield _create

    if created:
        async with AsyncSessionLocal() as session:
            await session.execute(delete(User).where(User.id.in_(created)))
            await session.commit()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _forged_token(subject: str, role: str, secret: str) -> str:
    return jwt.encode(
        {"sub": subject, "role": role, "type": "access", "exp": 9999999999},
        secret,
        algorithm="HS256",
    )


async def _update_user(user_id: uuid.UUID, **fields: object) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(update(User).where(User.id == user_id).values(**fields))
        await session.commit()


async def _first_policy_id(client: AsyncClient, headers: dict[str, str]) -> int:
    response = await client.get(POLICIES_URL, headers=headers)
    assert response.status_code == 200, response.text
    policies = response.json()
    if not policies:
        pytest.skip("No policy rules are seeded in the database.")
    return policies[0]["id"]


# ---------------------------------------------------------------------------
# Successful authentication against a real database user
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_with_database_user_returns_usable_token(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user(role="admin")

    response = await client.post(
        LOGIN_URL, json={"email": user.email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().access_token_expire_minutes * 60
    token = body["access_token"]

    claims = jwt.decode(token, TEST_SECRET, algorithms=["HS256"])
    assert claims["sub"] == str(user.id)
    assert claims["role"] == "admin"
    assert claims["type"] == "access"


@pytest.mark.asyncio
async def test_token_is_persisted_and_reusable_for_me(
    client: AsyncClient, create_user: CreateUser
) -> None:
    """A single issued token authenticates repeated requests (session restoration)."""
    user = await create_user(role="operations")
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    token = login.json()["access_token"]

    for _ in range(2):
        me = await client.get(ME_URL, headers=_bearer(token))
        assert me.status_code == 200, me.text
        profile = me.json()
        assert profile["id"] == str(user.id)
        assert profile["email"] == user.email
        assert profile["role"] == "operations"
        assert profile["is_active"] is True


@pytest.mark.asyncio
async def test_login_does_not_return_password_hash(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user()
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    token = login.json()["access_token"]
    me = await client.get(ME_URL, headers=_bearer(token))

    for payload in (login.json(), me.json()):
        assert "hashed_password" not in payload
        assert PASSWORD not in str(payload)


@pytest.mark.asyncio
async def test_password_is_stored_as_argon2id_hash(create_user: CreateUser) -> None:
    user = await create_user(password=PASSWORD)
    assert user.hashed_password.startswith("$argon2id$")
    assert PASSWORD not in user.hashed_password


# ---------------------------------------------------------------------------
# Failed authentication scenarios
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user()
    response = await client.post(
        LOGIN_URL, json={"email": user.email, "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_login_rejects_unknown_email(client: AsyncClient) -> None:
    response = await client.post(
        LOGIN_URL,
        json={"email": f"missing-{uuid.uuid4().hex[:8]}@orderpulse.test", "password": PASSWORD},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_login_rejects_inactive_account(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user(is_active=False)
    response = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    assert response.status_code == 403
    assert response.json()["detail"] == "User account is inactive"


@pytest.mark.asyncio
async def test_me_requires_bearer_token(client: AsyncClient) -> None:
    response = await client.get(ME_URL)
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.asyncio
async def test_me_rejects_expired_token(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user()
    expired = create_access_token(str(user.id), user.role, expires_delta=timedelta(seconds=-5))

    response = await client.get(ME_URL, headers=_bearer(expired))
    assert response.status_code == 401
    assert response.json()["detail"] == "Token has expired"


@pytest.mark.asyncio
async def test_me_rejects_token_signed_with_wrong_secret(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user()
    forged = _forged_token(str(user.id), user.role, OTHER_SECRET)

    response = await client.get(ME_URL, headers=_bearer(forged))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_me_rejects_token_for_unknown_user(client: AsyncClient) -> None:
    ghost = create_access_token(str(uuid.uuid4()), "operations")
    response = await client.get(ME_URL, headers=_bearer(ghost))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


# ---------------------------------------------------------------------------
# Unauthorized API access and role enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_protected_endpoint_requires_authentication(client: AsyncClient) -> None:
    response = await client.get(ORDERS_URL)
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.asyncio
async def test_operations_user_is_forbidden_from_admin_endpoint(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user(role="operations")
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    headers = _bearer(login.json()["access_token"])

    policy_id = await _first_policy_id(client, headers)
    response = await client.put(f"{POLICIES_URL}/{policy_id}", json={}, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "Administrator privileges required"


@pytest.mark.asyncio
async def test_admin_user_can_update_policy(
    client: AsyncClient, create_user: CreateUser
) -> None:
    user = await create_user(role="admin")
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    headers = _bearer(login.json()["access_token"])

    policy_id = await _first_policy_id(client, headers)
    policies = (await client.get(POLICIES_URL, headers=headers)).json()
    policy = next(p for p in policies if p["id"] == policy_id)
    response = await client.put(
        f"{POLICIES_URL}/{policy_id}", json={"is_active": policy["is_active"]}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["id"] == policy_id


@pytest.mark.asyncio
async def test_deactivated_account_is_forbidden_on_protected_endpoint(
    client: AsyncClient, create_user: CreateUser
) -> None:
    """Authorization reflects the current row, not the token's issuance-time claims."""
    user = await create_user(role="operations")
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    headers = _bearer(login.json()["access_token"])
    assert (await client.get(ORDERS_URL, headers=headers)).status_code == 200

    await _update_user(user.id, is_active=False)
    response = await client.get(ORDERS_URL, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "User account is inactive"


@pytest.mark.asyncio
async def test_role_change_takes_effect_for_existing_token(
    client: AsyncClient, create_user: CreateUser
) -> None:
    """A DB promotion to admin grants admin access without issuing a new token."""
    user = await create_user(role="operations")
    login = await client.post(LOGIN_URL, json={"email": user.email, "password": PASSWORD})
    token = login.json()["access_token"]
    headers = _bearer(token)

    policy_id = await _first_policy_id(client, headers)
    denied = await client.put(f"{POLICIES_URL}/{policy_id}", json={}, headers=headers)
    assert denied.status_code == 403

    await _update_user(user.id, role="admin")

    promoted = await client.put(f"{POLICIES_URL}/{policy_id}", json={}, headers=headers)
    assert promoted.status_code == 200, promoted.text
    # The original token still carries role="operations"; the DB row governs access.
    assert jwt.decode(token, TEST_SECRET, algorithms=["HS256"])["role"] == "operations"
