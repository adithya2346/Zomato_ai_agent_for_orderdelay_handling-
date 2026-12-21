# Zomato OrderPulse — Delivery Risk Intelligence & Autonomous Order-Resolution Agent

Production-oriented food-delivery **risk intelligence** and **autonomous order-resolution** platform.
OrderPulse predicts delivery delay and SLA-breach risk with a PyTorch model, investigates abnormal
orders with an AI agent, and resolves them through a **deterministic policy & safety engine** that a
human operator can override — all surfaced in a real-time React operations console.

Built with **FastAPI**, **SQLAlchemy 2.0 (async)**, **PostgreSQL 16**, **PyTorch**, **React 18 +
TypeScript + Vite + Tailwind CSS**, and **Docker**.

> **Disclaimer:** All delivery telemetry, ML training data (25,000 synthetic records), refunds,
> customer notifications, and rider alerts are **simulated** for demonstration and testing. No real
> customer data, no real payments, and no third-party food-delivery integration are used.

---

## Table of Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Technology Stack](#technology-stack)
- [Repository Layout](#repository-layout)
- [Quick Start (Docker Compose)](#quick-start-docker-compose)
- [Environment Configuration](#environment-configuration)
- [Database Setup & Migrations](#database-setup--migrations)
- [Authentication & RBAC](#authentication--rbac)
- [API Documentation](#api-documentation)
- [Testing](#testing)
- [Performance](#performance)
- [Deployment](#deployment)
- [Security Considerations](#security-considerations)
- [Known Limitations](#known-limitations)
- [Project Documentation](#project-documentation)

---

## Features

- **ML risk intelligence** — a dual-head PyTorch network (`DeliveryRiskNet`) predicts **delivery delay
  in minutes** (regression) and **SLA-breach probability** (classification) from pre-delivery kitchen,
  rider, traffic, weather and order features, and maps them to a **risk tier** (`low` / `medium` /
  `high`) with per-order feature attributions.
- **Deterministic policy & safety engine** — a rules engine (not the AI) decides refund eligibility,
  Zomato Gold benefits, per-order caps, 30-day customer refund velocity, daily platform refund limits,
  and duplicate-resolution locks. The AI can *recommend*, but only the policy engine can *authorize*.
- **AI investigation agent** — a provider-independent LLM client (`openai`, `gemini`, or
  `deterministic_fallback`) that gathers database evidence, validates a recommendation against the
  policy engine, and persists a structured audit trail. It **fails over to a deterministic outcome**
  when no API key is configured or an external call fails.
- **Human-in-the-loop escalations** — high-risk or policy-conflicting cases are escalated for an
  operator to approve or reject, with a fully audited decision path.
- **Simulated external integrations** — `SimulatedRefundService` (`perf-txn-*` references),
  `SimulatedNotificationService` (SMS / push / email / in-app), and `SimulatedRiderAlertService`
  (urgency + re-route actions).
- **Operations console** — Overview KPIs, Live Order Monitoring (search / filter / sort / pagination),
  Order Detail Console, AI Investigation Console, Resolution & Escalation Management, Analytics & ML,
  and an admin-only Administration page, in a futuristic dark/light dashboard.
- **Secure access** — JWT bearer authentication (Argon2id password hashing) with role-based access
  control (`admin` / `operations`) resolved from the **database**, never from token claims.
- **Production hardening** — per-client rate limiting (with a stricter credential bucket),
  request-body size limits, correlation IDs (`X-Request-ID`), structured access logs, configurable
  CORS, non-root container user, and fail-fast secret validation.
- **Performance engineering** — database-level filtering/sorting/pagination, `LATERAL` / `DISTINCT ON`
  latest-prediction access, consolidated `FILTER`-aggregate dashboards, an explicit connection-pool +
  timeout budget, and CPU-bound inference offloaded to a bounded worker pool.

---

## Screenshots

Captured from a locally running instance (real data, dark theme).

| Login | Operations Overview |
| :---: | :---: |
| ![Login](docs/screenshots/00-login.png) | ![Overview](docs/screenshots/01-overview-dashboard.png) |

| Live Order Monitoring | Order Detail Console |
| :---: | :---: |
| ![Live Orders](docs/screenshots/02-live-orders.png) | ![Order Detail](docs/screenshots/03-order-detail.png) |

| AI Investigation Console | Resolution & Safety Management |
| :---: | :---: |
| ![AI Agent Console](docs/screenshots/04-ai-agent-console.png) | ![Resolutions](docs/screenshots/05-resolutions.png) |

| Analytics & ML Performance | Administration (admin only) |
| :---: | :---: |
| ![Analytics & ML](docs/screenshots/06-analytics-ml.png) | ![Administration](docs/screenshots/07-administration.png) |

---

## Architecture

OrderPulse is a classic three-tier application: a React SPA, a FastAPI service, and a PostgreSQL
database, with a PyTorch inference component and an optional external LLM provider.

```mermaid
flowchart TB
    subgraph Client["Browser"]
        UI["React 18 + TypeScript SPA<br/>(Vite, Tailwind, Recharts, TanStack Query)"]
    end

    subgraph API["FastAPI service"]
        MW["Middleware chain<br/>CORS · Rate limit · Body-size · Request-ID"]
        AUTH["Auth &amp; RBAC<br/>JWT (HS256) · Argon2id · require_*"]
        ROUTES["API routers<br/>orders · predictions · resolutions ·<br/>agent · escalations · dashboard · policies · health"]
        POLICY["Deterministic policy engine<br/>refund limits · velocity · duplicate locks"]
        AGENT["Investigation agent<br/>evidence gathering + audit trail"]
        LLM["LLM client<br/>openai / gemini / deterministic fallback"]
        INF["PyTorch inference<br/>bounded thread pool"]
    end

    subgraph Data["Data &amp; ML"]
        DB[("PostgreSQL 16<br/>orders · predictions · resolutions ·<br/>investigations · escalations · users")]
        MODEL["DeliveryRiskNet<br/>model.pt + preprocessor.joblib"]
    end

    EXT["External LLM provider<br/>(optional)"]

    UI -->|"HTTPS + Bearer token"| MW
    MW --> AUTH --> ROUTES
    ROUTES --> POLICY
    ROUTES --> AGENT
    ROUTES --> INF
    AGENT --> LLM
    LLM -.->|"no key / failure"| AGENT
    LLM --> EXT
    INF --> MODEL
    ROUTES --> DB
    POLICY --> DB
    AGENT --> DB
```

**Request lifecycle (protected endpoint):**

```
Browser ──Bearer JWT──▶ CORS ──▶ Rate limit ──▶ Body-size ──▶ Request-ID ──▶
   require_authenticated_user / require_operations / require_admin
   (validate JWT ▶ reload user from DB ▶ check role + is_active)
   ──▶ route handler ──▶ [policy engine | agent | inference pool | SQL] ──▶ JSON
```

### Core components

| # | Component | Location | Responsibility |
| --- | --- | --- | --- |
| 1 | ML Risk Intelligence | `backend/app/ml/`, `services/prediction_service.py` | Dual-head PyTorch delay + SLA-breach model and scoring |
| 2 | Deterministic Policy & Safety Engine | `services/policy_engine.py` | Refund eligibility, caps, velocity, duplicate locks |
| 3 | AI Investigation Agent | `services/agent_service.py`, `llm_service.py` | Evidence-based investigation + provider fallback |
| 4 | Simulated Integrations | `services/refund_service.py`, `notification_service.py`, `rider_service.py` | Refunds, notifications, rider alerts |
| 5 | Resolution Service | `services/resolution_service.py` | Atomic, idempotent resolution execution |
| 6 | Async Data Layer | `core/database.py`, `api/queries.py` | Connection pool, timeouts, optimized query helpers |
| 7 | React Operations Console | `frontend/` | Dashboard, orders, investigations, resolutions, analytics, admin |

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, TypeScript 5.6, Vite 5, Tailwind CSS 3, TanStack Query 5, Recharts 2, React Router 6, Axios, lucide-react |
| Backend | Python 3.11+, FastAPI, Uvicorn, Pydantic v2 + pydantic-settings |
| Data | SQLAlchemy 2.0 (async), asyncpg, PostgreSQL 16, Alembic |
| ML | PyTorch, scikit-learn, pandas, numpy, joblib |
| Security | PyJWT (HS256), argon2-cffi (Argon2id) |
| Quality | pytest, pytest-asyncio, Ruff, Vitest + Testing Library |
| Ops | Docker / Docker Compose, k6 (load testing), Nginx (frontend image) |

---

## Repository Layout

```
Zomato-OrderPulse/
├── backend/
│   ├── alembic/                # migrations (0001 → 0005)
│   ├── app/
│   │   ├── api/                # routers, RBAC dependencies, optimized queries
│   │   ├── core/               # config, database, security, middleware, concurrency, logging
│   │   ├── ml/                 # model, preprocessing, training, artifacts
│   │   ├── models/             # SQLAlchemy ORM models
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # policy engine, agent, LLM, resolutions, integrations
│   │   ├── db_seed.py          # idempotent seeding + operator provisioning
│   │   └── main.py             # app factory, middleware, lifespan
│   ├── perf/                   # k6 load tests + performance reports
│   └── tests/                  # pytest suite (130 tests)
├── frontend/
│   └── src/                    # pages, auth, api client, components, types
├── docs/                       # screenshots, internship report, demo script, release notes
├── DEPLOYMENT.md               # Neon + Render + Vercel guide
├── docker-compose.yml
├── render.yaml
└── README.md
```

---

## Quick Start (Docker Compose)

1. **Copy the environment template:**
   ```bash
   cp .env.example .env
   ```
   *(Set `POSTGRES_PORT=5433` if `5432` is already in use locally.)*

2. **Set a JWT secret and provision an operator** in `.env`:
   ```ini
   JWT_SECRET_KEY=<output of: python -c "import secrets;print(secrets.token_urlsafe(48))">
   SEED_ADMIN_EMAIL=admin@example.com
   SEED_ADMIN_PASSWORD=<a strong password>
   ```

3. **Start all three services** (PostgreSQL, FastAPI backend, React frontend):
   ```bash
   docker compose up -d --build
   ```
   On boot the backend container runs `alembic upgrade head`, seeds restaurants / riders / policy
   rules and any configured operator accounts (`python -m app.db_seed`), then starts Uvicorn.

4. **Open the app:**
   - Frontend: http://localhost:5173
   - API docs (Swagger): http://localhost:8000/docs
   - Health: http://localhost:8000/api/v1/health

---

## Environment Configuration

All settings are read from the environment (or a local `.env`). See [`.env.example`](.env.example)
and [`frontend/.env.example`](frontend/.env.example) for a ready-to-copy template.

### Application

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `Zomato OrderPulse` | Application display name |
| `APP_ENV` | `development` | Environment (`development`, `production`) |
| `DEBUG` | `false` | Enable debug logging |
| `API_V1_PREFIX` | `/api/v1` | Router prefix |

### API hardening (Phase 9.9)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `CORS_ALLOW_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed browser origins |
| `MAX_REQUEST_BODY_BYTES` | `1000000` | Requests with a larger `Content-Length` are rejected with `413` (0 disables) |
| `RATE_LIMIT_ENABLED` | `true` | Enable per-client fixed-window rate limiting |
| `RATE_LIMIT_PER_MINUTE` | `6000` | General per-client request budget |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `20` | Stricter per-client budget for `/auth/login` |
| `REQUEST_ID_HEADER` | `X-Request-ID` | Correlation-id header echoed on every response |

### Database

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DATABASE_URL` | *(required)* | Async SQLAlchemy URL (`postgresql+asyncpg://…`) |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `orderpulse` / … / `orderpulse_db` | Compose-managed PostgreSQL credentials |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `localhost` / `5432` | Compose host/port mapping |

### Connection pool &amp; timeouts (Phase 9.8)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DB_POOL_SIZE` | `10` | Persistent pooled connections |
| `DB_MAX_OVERFLOW` | `20` | Extra connections allowed above the pool |
| `DB_POOL_TIMEOUT_SECONDS` | `10` | Max wait for a free connection before erroring |
| `DB_POOL_RECYCLE_SECONDS` | `1800` | Recycle connections older than this (`-1` disables) |
| `DB_STATEMENT_TIMEOUT_MS` | `30000` | Server-side `statement_timeout` (+ asyncpg command timeout) |
| `DB_IDLE_TX_TIMEOUT_MS` | `60000` | Server-side `idle_in_transaction_session_timeout` |
| `DB_STATEMENT_CACHE_SIZE` | `-1` | asyncpg prepared-statement cache; set `0` for a transaction-pooling proxy (Neon PgBouncer) |

> Keep `WEB_CONCURRENCY × (DB_POOL_SIZE + DB_MAX_OVERFLOW) < PostgreSQL max_connections`.

### Concurrency (Phase 9.8)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ML_INFERENCE_MAX_WORKERS` | `2` | Bounded thread pool for CPU-bound PyTorch inference |
| `WEB_CONCURRENCY` | `1` | Uvicorn worker processes (consumed by the container CMD) |

### Postgres password &amp; application

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DAILY_REFUND_LIMIT_INR` | `5000` | Daily platform-wide refund ceiling |
| `MAX_PER_ORDER_REFUND_INR` | `1000` | Per-order refund ceiling |

### LLM / AI agent

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `openai` | `openai`, `gemini`, or `deterministic_fallback` |
| `LLM_MODEL` | `gpt-4o-mini` | Model identifier |
| `LLM_API_KEY` / `OPENAI_API_KEY` | *(empty)* | Provider key; empty ⇒ deterministic fallback |
| `LLM_BASE_URL` | *(empty)* | Optional custom endpoint |
| `LLM_TIMEOUT_SECONDS` | `15.0` | External request timeout |

### Authentication / JWT

| Variable | Default | Description |
| :--- | :--- | :--- |
| `JWT_SECRET_KEY` | *(empty)* | **Required** HS256 signing key; empty ⇒ auth fails fast (500) |
| `JWT_ALGORITHM` | `HS256` | Signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access-token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Reserved (refresh flow not implemented) |

### Operator provisioning

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` | *(empty)* | Admin account created by `python -m app.db_seed` |
| `SEED_OPERATIONS_EMAIL` / `SEED_OPERATIONS_PASSWORD` | *(empty)* | Operations account created by the seed |

### Frontend

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend API base (compiled in at build time) |

> **Never commit secrets.** `.env` is git-ignored; production values live in the hosting provider's
> environment settings.

---

## Database Setup &amp; Migrations

Schema is managed by **Alembic**. Current head: `0005_phase9_performance_indexes`.

```powershell
cd backend
# Apply all migrations
.venv\Scripts\alembic.exe upgrade head
# Seed restaurants, riders, policy rules and any configured operators (idempotent)
.venv\Scripts\python.exe -m app.db_seed
```

Key tables: `orders`, `restaurants`, `riders`, `risk_predictions`, `complaints`, `resolutions`,
`notifications`, `rider_alerts`, `order_investigations`, `agent_audit_logs`, `escalations`,
`policy_rules`, `users`. Migration `0005` adds the `(order_id, created_at DESC, id DESC)` and listing
indexes that back the Phase 9 read optimizations.

**Never run destructive operations** (`drop`, `downgrade` on live data) without a prior backup — see
[DEPLOYMENT.md](DEPLOYMENT.md).

---

## Authentication & RBAC

JWT bearer authentication is backed by **Argon2id** password hashing. The `JWT_SECRET_KEY` must be
non-empty; if it is missing the auth endpoints return `500 Authentication is not configured` and no
empty or hardcoded secret is ever used.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"   # generate a secret
```

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Public | Exchange email + password for a signed access token |
| `GET` | `/api/v1/auth/me` | Bearer | Return the authenticated user's public profile |

Authorization is re-resolved from the database on every request — the token's `role` claim is never
trusted for an access decision, so a role change or deactivation takes effect immediately.

### Permission matrix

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

### RBAC dependencies

| Dependency | Effect |
| :--- | :--- |
| `get_current_user` | Validates the bearer token and returns the active database user |
| `require_authenticated_user` | Any authenticated, active user |
| `require_operations` | `operations` and `admin` (admin is a superset) |
| `require_admin` | `admin` only |

Account provisioning is done exclusively through `python -m app.db_seed` from environment-supplied
credentials; the seed is idempotent and never overwrites an existing email.

---

## API Documentation

FastAPI generates live, interactive documentation:

- **Swagger UI** — `http://localhost:8000/docs`
- **ReDoc** — `http://localhost:8000/redoc`
- **OpenAPI JSON** — `http://localhost:8000/openapi.json`

Router groups: `health`, `auth`, `orders`, `predictions`, `resolutions`, `agent`, `escalations`,
`dashboard`, `policies`. See the [permission matrix](#permission-matrix) for access requirements and
the [Releases notes](docs/RELEASE_NOTES.md) for behavioral details.

---

## Testing

### Backend (pytest — 130 tests)

```powershell
cd backend
.venv\Scripts\ruff.exe check .
.venv\Scripts\pytest.exe -v
```

Covers: health &amp; DB, ML + predictions, policy &amp; resolutions, agent investigations, auth
endpoints/integration/security, RBAC, dashboard aggregates, orders listing, concurrency/timeouts,
API hardening, and end-to-end workflows.

### Frontend (Vitest)

```powershell
cd frontend
npm install
npm run test        # Vitest + Testing Library
npm run build       # tsc -b && vite build (type-check + production build)
```

### Load tests (k6, Docker)

```powershell
docker run --rm -i --add-host=host.docker.internal:host-gateway `
  -v "$PWD/backend/perf/k6:/scripts" `
  -e BASE_URL=http://host.docker.internal:8000 `
  -e MODE=steady -e RATE=20 -e DURATION=60s `
  -e PERF_EMAIL=<operator email> -e PERF_PASSWORD=<password> `
  grafana/k6 run /scripts/load_test.js
```

See [`backend/perf/k6/README.md`](backend/perf/k6/README.md) for the full harness (smoke / steady /
ramp) and environment variables.

---

## Performance

Phase 9 reworked the read path with database-level filtering/sorting/pagination, `LATERAL` /
`DISTINCT ON` latest-prediction access, consolidated SQL aggregates, an explicit pool/timeout budget,
and CPU-bound inference offloaded to a bounded worker pool. Against the Phase 9.5 baseline, the
steady-state **20 RPS** run on a **single Uvicorn worker** improved:

| Metric | Phase 9.5 | Phase 9.10 |
| :--- | ---: | ---: |
| Throughput | 8.31 RPS | **18.90 RPS** (+127%) |
| Error rate | 0.78% | **0.00%** |
| Latency p50 | 15,692 ms | **440 ms** |
| Latency p95 | 28,563 ms | **3,061 ms** |
| Latency p99 | 31,465 ms | **4,072 ms** |

Full analysis, per-endpoint breakdowns and the (intentional) overload probe are in
[`backend/perf/PHASE9_10_PERFORMANCE_REPORT.md`](backend/perf/PHASE9_10_PERFORMANCE_REPORT.md); raw
k6 summaries are under `backend/perf/k6/results/`.

---

## Deployment

The production target is **Neon PostgreSQL + Render (backend) + Vercel (frontend)**. The repository
ships the configuration ([`render.yaml`](render.yaml), [`frontend/vercel.json`](frontend/vercel.json))
but **no secrets** — those are entered in the provider dashboards.

See **[DEPLOYMENT.md](DEPLOYMENT.md)** for the complete guide (Neon URL conversion, Render blueprint,
Vercel project settings, CORS wiring, verification checklist, and backup/rollback procedures).

---

## Security Considerations

- **No secrets in the repository** — `.env` is git-ignored; the app fails fast when `JWT_SECRET_KEY`
  is missing.
- **Argon2id** password hashing; passwords and hashes are never returned or logged.
- **Authorization from the database** — roles and active status are re-read per request.
- **Rate limiting** — a general per-client budget plus a stricter bucket for `/auth/login`.
- **Request-size limits** — oversized bodies are rejected before buffering.
- **Deterministic financial guardrails** — the AI cannot mutate financial state; refunds pass through
  the policy engine with per-order and daily caps and duplicate-resolution locks.
- **Least-privilege container** — the backend image runs as a non-root user.
- **Structured observability** — every request carries a correlation id; access logs contain no tokens
  or credentials.

---

## Known Limitations

- **Simulated domain** — telemetry, refunds, notifications, rider alerts and ML training data are
  synthetic; there is no real Zomato/payment integration.
- **Single-worker rate limiter** — the limiter is in-process and therefore per-instance; a multi-worker
  or multi-instance deployment needs a shared store (e.g. Redis) for a global budget.
- **No refresh-token flow** — access tokens simply expire after `ACCESS_TOKEN_EXPIRE_MINUTES`;
  `REFRESH_TOKEN_EXPIRE_DAYS` is reserved. Logout is a client-side state clearance (stateless JWTs are
  not revoked server-side).
- **Inference artifact required** — if the PyTorch artifacts are absent, `/predictions` returns `503`
  until the model is trained (`python -m app.ml.train`).
- **LLM optional** — without an API key the investigation agent uses its deterministic fallback, so
  AI narratives are templated rather than model-generated.
- **Managed-Postgres pooling** — using Neon's pooled endpoint requires `DB_STATEMENT_CACHE_SIZE=0`
  (PgBouncer transaction mode cannot use server-side prepared statements).

---

## Project Documentation

| Document | Description |
| :--- | :--- |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Production deployment (Neon + Render + Vercel) and rollback |
| [`docs/INTERNSHIP_REPORT.md`](docs/INTERNSHIP_REPORT.md) | Internship project report |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | Guided demonstration of the main workflows |
| [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md) | Release history and notes |
| [`backend/perf/PHASE9_10_PERFORMANCE_REPORT.md`](backend/perf/PHASE9_10_PERFORMANCE_REPORT.md) | Performance validation report |
| [`PHASE7_TESTING_REPORT.md`](PHASE7_TESTING_REPORT.md) | Historical testing report |

---

> **Demo project.** Not affiliated with Zomato. All data is synthetic and generated for
> demonstration, testing and educational purposes.
