# Production Deployment Guide (Phase 10.0)

Target architecture:

| Layer | Provider | Notes |
| --- | --- | --- |
| Database | **Neon** (serverless PostgreSQL 16) | `DATABASE_URL` with `?ssl=require` |
| Backend | **Render** (Docker web service) | builds `backend/Dockerfile`, health check `/api/v1/health` |
| Frontend | **Vercel** (Vite static site) | `frontend/` directory, `VITE_API_BASE_URL` points at Render |

The repository ships the deployment configuration (`render.yaml`, `frontend/vercel.json`)
but **no secrets**. Everything below is committed; the values marked *secret* are
entered in the provider dashboards and are never stored in git.

## What you must provide (secrets & decisions)

| Item | Where it goes | Notes |
| --- | --- | --- |
| Neon `DATABASE_URL` | Render env var | Secret. Append `?ssl=require`. |
| `JWT_SECRET_KEY` | Render env var | Secret. Leave blank on Render to have it auto-generated. |
| `CORS_ALLOW_ORIGINS` | Render env var | The deployed Vercel URL, e.g. `https://orderpulse.vercel.app`. |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` | Render env var | Secret. Provisions the first production admin. |
| `OPENAI_API_KEY` | Render env var (optional) | If unset, the agent uses its deterministic fallback. |
| `VITE_API_BASE_URL` | Vercel env var | e.g. `https://orderpulse-backend.onrender.com/api/v1`. |
| Neon project region | Decision | Keep it equal to the Render region (default in `render.yaml`: `singapore`). |

Nothing else is required. No secret is ever written to a tracked file.

## 1. Neon PostgreSQL

1. Create a Neon project (PostgreSQL 16) in the region matching `render.yaml`.
2. Copy the connection string. It looks like
   `postgresql://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/DBNAME?sslmode=require`.
3. Convert it for asyncpg:
   - scheme `postgresql://` -> `postgresql+asyncpg://`
   - **`sslmode=require` -> `ssl=require`** (SQLAlchemy passes the query value
     straight to asyncpg, which wants `ssl`, not `sslmode`).
   - If you use Neon's **pooled** endpoint (host contains `-pooler`), keep
     `DB_STATEMENT_CACHE_SIZE=0` (already set in `render.yaml`), because PgBouncer
     in transaction mode cannot use server-side prepared statements.

## 2. Render backend

1. Render Dashboard -> **New -> Blueprint** -> select this repository.
2. Render reads `render.yaml`, builds `backend/Dockerfile`, and prompts for the
   `sync: false` secrets listed above (`DATABASE_URL`, `CORS_ALLOW_ORIGINS`,
   `SEED_ADMIN_*`, `OPENAI_API_KEY`). `JWT_SECRET_KEY` is auto-generated.
3. Deploy. On boot the container runs, in order:
   `alembic upgrade head` -> `python -m app.db_seed` -> `uvicorn ... --port $PORT`.
4. Confirm `https://<service>.onrender.com/api/v1/health` returns
   `{"status":"healthy","database":"connected", ...}`.

Connection-pool sizing: keep
`WEB_CONCURRENCY * (DB_POOL_SIZE + DB_MAX_OVERFLOW) < Neon max_connections`.
`render.yaml` ships `1 * (5 + 10) = 15`, which is safe on the Neon free tier.
Raise `WEB_CONCURRENCY` only after raising the pool budget accordingly.

## 3. Vercel frontend

1. Vercel Dashboard -> **Add New -> Project** -> import this repository.
2. Set **Root Directory** to `frontend`. Vercel picks up `frontend/vercel.json`
   (Vite preset, `dist` output, SPA rewrite to `index.html`).
3. Add environment variable `VITE_API_BASE_URL=https://<render-service>.onrender.com/api/v1`.
4. Deploy. `VITE_API_BASE_URL` is compiled in at build time, so re-deploy after changing it.

## 4. Wire CORS

Set the Render `CORS_ALLOW_ORIGINS` to the exact Vercel origin (no trailing slash),
e.g. `https://orderpulse.vercel.app`. Multiple origins are comma-separated.
Until this matches, the browser blocks API calls with a CORS error.

## 5. Verification checklist

- [ ] `GET /api/v1/health` -> 200 with `"database":"connected"`.
- [ ] `POST /api/v1/auth/login` with the seeded admin returns an access token.
- [ ] Login through the Vercel UI lands on the dashboard.
- [ ] RBAC: an `operations` account gets 403 on admin-only routes.
- [ ] Dashboard, Orders, Order detail, Investigations, Resolutions, Escalations,
      Analytics and ML metrics pages all render with live data.
- [ ] AI investigation returns a recommendation (real provider or deterministic fallback).
- [ ] Unauthenticated requests to protected routes return 401.

## 6. Logging & health

- The backend emits structured logs; every request carries a correlation id
  (`X-Request-ID`) in the access line, and secrets/tokens are never logged.
- Render health check path is `/api/v1/health` (declared in `render.yaml`).

## 7. Backup & rollback

**Database (Neon)**
- Neon keeps point-in-time restore history on paid plans; on the free tier take a
  manual `pg_dump` before any schema change:
  `pg_dump "$NEON_URL" -Fc -f orderpulse_$(date +%Y%m%d).dump`.
- Restore: `pg_restore -d "$NEON_URL" --clean orderpulse_YYYYMMDD.dump`.

**Backend (Render)**
- Rollback = redeploy a previous successful deploy (Render keeps deploy history).
- Schema rollback: `alembic downgrade -1` (or to a named revision) from the
  Render shell, then redeploy the matching image.

**Frontend (Vercel)**
- Rollback = promote a previous deployment in the Vercel dashboard.

## 8. Security notes

- No secret is committed; `.env` is git-ignored and providers hold the values.
- Passwords are Argon2id hashes; access tokens are HS256 JWTs signed with
  `JWT_SECRET_KEY`.
- `JWT_SECRET_KEY` must be non-empty — the app fails fast otherwise.
- Rate limiting, request-size limits and CORS are active in production
  (`RATE_LIMIT_ENABLED=true` by default).
- Role checks are resolved from the database, not from JWT claims.
