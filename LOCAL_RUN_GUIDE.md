# Zomato OrderPulse — Local Run Guide

This guide runs the full stack **locally only** (no cloud deployment). It covers the
PostgreSQL database, the FastAPI backend, and the React frontend, plus the exact
commands used to verify the project for internship submission.

> All credentials below are **placeholders**. Replace them with your own values in a
> local `.env` file. Never commit real secrets.

---

## 1. Prerequisites

| Tool | Purpose | Notes |
|------|---------|-------|
| Docker Desktop | Runs PostgreSQL 16 | Start the engine before running the DB container |
| Python 3.11+ | Backend runtime | Virtual env lives at `backend\.venv` |
| Node.js 18+ / npm | Frontend runtime | |
| Git | Version control | History on `main` is preserved |

---

## 2. Environment Files

Two env files are used:

- **`.env.example`** — committed template with every required key and safe placeholders.
- **`.env`** — your local, **git-ignored** file with real values.

### Required keys (`Settings` in `backend/app/core/config.py`)

| Key | Required? | Purpose |
|-----|-----------|---------|
| `APP_NAME`, `APP_ENV`, `DEBUG`, `API_V1_PREFIX` | No (have defaults) | App metadata |
| `CORS_ALLOW_ORIGINS` | Recommended | Comma-separated allowed origins |
| `MAX_REQUEST_BODY_BYTES`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_PER_MINUTE`, `AUTH_RATE_LIMIT_PER_MINUTE`, `REQUEST_ID_HEADER` | No | API hardening |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_HOST` / `POSTGRES_PORT` | Yes | DB container config |
| `DATABASE_URL` | **Yes (no default)** | Async SQLAlchemy URL used by FastAPI + Alembic |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_TX_TIMEOUT_MS`, `DB_STATEMENT_CACHE_SIZE`, `DB_ECHO` | No | Pool & logging |
| `ML_INFERENCE_MAX_WORKERS` | No | Bounded PyTorch thread pool |
| `DAILY_REFUND_LIMIT_INR`, `MAX_PER_ORDER_REFUND_INR` | No | Policy-engine refund guardrails |
| `WEB_CONCURRENCY` | No | Uvicorn workers (container CMD only) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `OPENAI_API_KEY`, `LLM_BASE_URL`, `LLM_TIMEOUT_SECONDS` | No | Optional LLM (agent falls back deterministically if unset) |
| `JWT_SECRET_KEY` | **Yes for login** | Empty value ⇒ auth fails with a 500 until set |
| `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | No | Token settings |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` / `SEED_OPERATIONS_EMAIL` / `SEED_OPERATIONS_PASSWORD` | Needed to provision operators | Consumed by `python -m app.db_seed` |

Frontend: **`VITE_API_BASE_URL`** (see `frontend/.env.example`),
default `http://localhost:8000/api/v1`.

### Findings for the current local `.env`

The existing `.env` is missing several keys. Recommended additions:

- `JWT_SECRET_KEY` — **required**, otherwise every login returns HTTP 500.
- `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` (and optionally `SEED_OPERATIONS_*`) — required to create operator accounts.
- `CORS_ALLOW_ORIGINS` — recommended so the browser dev origin is allowed.
- DB pool / timeout / `ML_INFERENCE_MAX_WORKERS` / refund limits — optional (safe defaults apply).

Generate a strong JWT secret (copy the output into `.env`):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 3. Start PostgreSQL (Docker)

From the project root:

```powershell
docker compose up -d postgres
docker ps --filter "name=orderpulse-postgres"
```

Expect the container to report `Up (healthy)`. The host port is `5433`
(per `POSTGRES_PORT`), so `DATABASE_URL` must point at port **5433**:

```
postgresql+asyncpg://orderpulse:<password>@localhost:5433/orderpulse_db
```

> If Docker isn't running, launch Docker Desktop first, then re-run the command.

---

## 4. Run the Backend

```powershell
cd backend

# (first time) create & activate the virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# apply migrations, then provision operators
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db_seed

# start the API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Wait until startup completes — the PyTorch model loads at boot, so the first
seconds consume CPU before the port accepts traffic.

Health check (public, no auth):

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

API docs: `http://127.0.0.1:8000/docs`

---

## 5. Run the Frontend

Open a **second** terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## 6. Verification Checklist

| Check | How |
|-------|-----|
| Login | Sign in with a seeded operator (admin/operations) |
| Health | `GET /api/v1/health` → `status=healthy`, `database=connected` |
| Dashboard | KPI summary, risk distribution, resolution totals load |
| Orders | List loads with server-side filter/sort/pagination |
| AI Investigation | `POST /api/v1/agent/investigate` returns structured findings |
| Resolutions | History and escalation views populate |
| Analytics | Prediction metrics (`v1.0.0-synthetic`) render |

---

## 7. Quality Gates

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app tests alembic

# Frontend
cd frontend
npm test
npm run build
```

---

## 8. Troubleshooting

- **Login returns 500** → `JWT_SECRET_KEY` is empty in `.env`. Set it and restart the backend.
- **`ConnectionRefusedError` / WinError 1225 on Alembic** → Docker (and thus PostgreSQL) isn't running. Start Docker Desktop and re-run.
- **No accounts to log in with** → set `SEED_ADMIN_*` in `.env` and re-run `python -m app.db_seed` (existing emails are never overwritten).
- **Backend health unreachable for ~1 minute after start** → expected while the PyTorch model loads; wait and retry.
- **Neon/`sslmode`** → use `?ssl=require` (not `sslmode`) in `DATABASE_URL`; not needed for local.

---

## 9. Notes

- `.env` is git-ignored and must stay out of version control — never commit secrets.
- Logout is a client-side token clear; stateless JWTs are not server-revoked.
- Performance scratch files under `backend/perf/` are untracked working artifacts, not part of the app.
