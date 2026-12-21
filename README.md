# Zomato OrderPulse – Delivery Risk Intelligence & Autonomous Order-Resolution Agent

Production-oriented food delivery risk intelligence and autonomous order-resolution prototype built with **FastAPI**, **PyTorch**, **PostgreSQL**, **React + Vite + Tailwind CSS**, and **Docker**.

> **Disclaimer:** All delivery telemetry, ML training data (25,000 synthetic records), refunds, customer notifications, and rider alerts are simulated for demonstration and testing purposes. No real customer data or payment gateways are used.

---

## Architecture Overview

1. **ML Risk Intelligence (`backend/app/ml/`)**
   - Dual-head PyTorch neural network (`DeliveryRiskNet`) predicting **delivery delay in minutes** (regression) and **SLA breach probability** (classification) from pre-delivery restaurant, kitchen, rider, traffic, weather, and order features.
2. **Deterministic Policy & Safety Engine (`backend/app/services/policy_engine.py`)**
   - Evaluates refund eligibility, Zomato Gold benefits, per-order caps, 30-day customer refund velocity, daily platform refund limits, and duplicate resolution locks (`order_id` + `idempotency_key`).
   - Enforces hard financial invariants: AI agents **cannot** directly issue refunds or mutate financial state.
3. **AI Investigation Agent (`backend/app/services/agent_service.py`, `llm_service.py`)**
   - Provider-independent LLM client (`openai`, `gemini`, or `deterministic_fallback`) with strict Pydantic JSON validation and automatic fallback when no API key is configured or an external call fails.
   - Persists structured findings in `order_investigations` and `agent_audit_logs`.
4. **Simulated Integrations (`backend/app/services/`)**
   - `SimulatedRefundService` (`SIM-TXN-*` references), `SimulatedNotificationService` (SMS/push/email/in-app), and `SimulatedRiderAlertService` (urgency + re-route actions).
5. **React Operations Dashboard (`frontend/`)**
   - Overview KPIs, Live Order Monitoring (search, filter, sort, pagination), Order Detail Console, AI Investigation Console, Resolution & Escalation Management, and Recharts Analytics.

---

## Quick Start (Docker Compose)

1. **Copy environment template:**
   ```bash
   cp .env.example .env
   ```
   *(Update `POSTGRES_PORT=5433` if port `5432` is already in use locally.)*

2. **Start all 3 services (PostgreSQL, FastAPI Backend, React Frontend):**
   ```bash
   docker compose up -d --build
   ```
   On startup, the backend container automatically runs `alembic upgrade head`, seeds default restaurants, riders, and policy rules (`python -m app.db_seed`), and starts Uvicorn.

3. **Access the application:**
   - **Frontend Dashboard:** http://localhost:5173
   - **Backend API Docs (Swagger):** http://localhost:8000/docs
   - **Health Check:** http://localhost:8000/api/v1/health

---

## Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `Zomato OrderPulse` | Application display name |
| `APP_ENV` | `development` | Environment (`development`, `production`) |
| `DEBUG` | `true` | Enable debug logging |
| `API_V1_PREFIX` | `/api/v1` | FastAPI router prefix |
| `POSTGRES_USER` | `orderpulse` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `change_me_in_local_env` | PostgreSQL password |
| `POSTGRES_DB` | `orderpulse_db` | PostgreSQL database name |
| `POSTGRES_HOST` | `localhost` | Hostname (`postgres` inside Docker) |
| `POSTGRES_PORT` | `5432` | Host port mapped to PostgreSQL |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async SQLAlchemy connection string |
| `LLM_PROVIDER` | `openai` | `openai`, `gemini`, or `deterministic_fallback` |
| `LLM_MODEL` | `gpt-4o-mini` | LLM model identifier |
| `LLM_API_KEY` | *(empty)* | Optional API key; empty triggers deterministic fallback |
| `LLM_TIMEOUT_SECONDS` | `15.0` | HTTP timeout for external LLM requests |
| `JWT_SECRET_KEY` | *(empty)* | **Required** signing key for JWT access tokens. Empty disables token issuance (login returns 500). |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access token lifetime in minutes |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Reserved refresh token lifetime (refresh flow not yet implemented) |
| `SEED_ADMIN_EMAIL` | *(empty)* | Admin account email provisioned by `python -m app.db_seed` (empty skips) |
| `SEED_ADMIN_PASSWORD` | *(empty)* | Admin account password (Argon2id-hashed on seed; never committed) |
| `SEED_OPERATIONS_EMAIL` | *(empty)* | Operations account email provisioned by the seed script (empty skips) |
| `SEED_OPERATIONS_PASSWORD` | *(empty)* | Operations account password (Argon2id-hashed on seed; never committed) |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Frontend API base URL (configured in `frontend/.env.example`) |

---

## Authentication (JWT)

Phase 8 introduces JWT bearer authentication backed by Argon2id password hashing.

### Configuration

Set a strong, private `JWT_SECRET_KEY` (at least 32 random bytes) before starting the
backend. If it is empty, token issuance and verification fail fast and the auth
endpoints return `500 Authentication is not configured` — no empty or hardcoded secret
is ever used.

```powershell
# Generate a suitable secret and add it to your .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Public | Exchange email + password for a signed access token |
| `GET` | `/api/v1/auth/me` | Bearer | Return the authenticated user's public profile |

#### `POST /api/v1/auth/login`

Request:
```json
{ "email": "ops@example.com", "password": "your-password" }
```
Response `200`:
```json
{ "access_token": "eyJhbGci...", "token_type": "bearer", "expires_in": 3600 }
```
Errors: `401` for an unknown email or wrong password, `403` for an inactive account,
`422` for an invalid payload, `500` when `JWT_SECRET_KEY` is not configured.

#### `GET /api/v1/auth/me`

Send the token as a bearer credential:
```powershell
curl.exe -H "Authorization: Bearer <access_token>" http://localhost:8000/api/v1/auth/me
```
Response `200`:
```json
{ "id": "…uuid…", "email": "ops@example.com", "role": "operations", "is_active": true, "created_at": "2026-01-01T00:00:00Z" }
```
Errors: `401` when the `Authorization` header is missing or the token is invalid/expired,
`403` when the account has been deactivated since the token was issued. Password hashes
are never included in any response.

---

## Role-Based Access Control (RBAC)

Phase 8.3 protects the API with reusable FastAPI dependencies. Every protected request
is authenticated from its bearer token **and** the caller is reloaded from the database,
so authorization always reflects the *current* persisted `role` and `is_active` flag —
the JWT `role` claim is never trusted for an access decision.

- `401 Unauthorized` — the `Authorization` header is missing or the token is invalid/expired.
- `403 Forbidden` — the token is valid but the account is inactive or lacks the required role.

### Roles

| Role | Description |
| :--- | :--- |
| `admin` | Full administrative access. Superset of `operations`. |
| `operations` | Operational access (orders, resolutions, investigations) but **not** administrative configuration. |

### Permission Matrix

| Method | Path | Public | Authenticated | `operations` | `admin` |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `GET` | `/api/v1/health` | ✅ | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/auth/login` | ✅ | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/auth/me` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/orders` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/orders/{order_id}` | – | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/orders/simulate` | – | – | ✅ | ✅ |
| `POST` | `/api/v1/predictions/score` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/predictions/metrics` | – | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/resolutions/evaluate` | – | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/resolutions/execute` | – | – | ✅ | ✅ |
| `GET` | `/api/v1/resolutions/history` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/resolutions/refunds/{order_id}` | – | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/agent/investigate` | – | – | ✅ | ✅ |
| `GET` | `/api/v1/agent/investigations` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/agent/investigations/{investigation_id}` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/escalations` | – | ✅ | ✅ | ✅ |
| `POST` | `/api/v1/escalations/{escalation_id}/decide` | – | – | ✅ | ✅ |
| `GET` | `/api/v1/dashboard/summary` | – | ✅ | ✅ | ✅ |
| `GET` | `/api/v1/policies` | – | ✅ | ✅ | ✅ |
| `PUT` | `/api/v1/policies/{policy_id}` | – | – | – | ✅ |

### Dependencies

| Dependency | Effect |
| :--- | :--- |
| `get_current_user` | Validates the bearer token and returns the active database user. |
| `require_authenticated_user` | Allows any authenticated, active user. |
| `require_operations` | Allows `operations` and `admin` (admin is a superset). |
| `require_admin` | Allows `admin` only. |

> Provisioning of accounts (initial admin) is handled by `python -m app.db_seed` — see below.

### Provisioning Operator Accounts

Accounts are created from environment-supplied credentials only; no password is ever
hardcoded. Set the seed variables in your local `.env`, run the seed script, then clear
the plaintext values. The seed is idempotent and never overwrites an existing email.

```powershell
cd backend
# In .env: SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD, SEED_OPERATIONS_EMAIL, SEED_OPERATIONS_PASSWORD
.venv\Scripts\python.exe -m app.db_seed
```

Passwords are stored as Argon2id hashes only. Under Docker Compose the backend runs this
seed automatically on startup, so setting the variables in `.env` is enough.

---

## Local Development & Testing

### Backend
```powershell
cd backend
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe -m app.db_seed
.venv\Scripts\ruff.exe check .
.venv\Scripts\pytest.exe -v
```

### Frontend
```powershell
cd frontend
npm install
npm run test
npm run build
```
