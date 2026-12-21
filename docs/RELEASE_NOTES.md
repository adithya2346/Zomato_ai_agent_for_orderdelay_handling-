# Release Notes — Zomato OrderPulse

All notable changes to Zomato OrderPulse, newest first. This project is a demonstration/internship
build; the domain data (telemetry, refunds, notifications, ML training data) is synthetic.

---

## [v1.0.0] — Final release

The first production-ready release: a fully tested, secure, load-validated, deploy-configured
risk-intelligence and autonomous-resolution platform.

### Highlights

- **ML risk intelligence** — dual-head PyTorch model (`DeliveryRiskNet`) predicting delivery delay and
  SLA-breach probability, mapped to low/medium/high risk tiers.
- **Deterministic policy & safety engine** — sole authority for refund decisions; enforces per-order
  (₹1,000) and daily (₹5,000) caps, refund velocity and duplicate-resolution locks.
- **AI investigation agent** — provider-independent LLM client (`openai` / `gemini` /
  `deterministic_fallback`) with database evidence gathering and full audit trail.
- **Operations console** — Overview, Live Orders, Order Detail, AI Agent Console, Resolutions &
  Escalations, Analytics & ML, and admin-only Administration.
- **Security** — JWT (HS256) + Argon2id, database-resolved RBAC, rate limiting, request-size limits,
  correlation ids and structured logging.
- **Performance** — measured against the Phase 9.5 baseline: throughput 8.31 → 18.90 RPS and p50 latency
  15,692 → 440 ms at 20 RPS on a single worker.
- **Deployment** — configuration for Neon PostgreSQL + Render + Vercel (secrets supplied at deploy time).
- **Documentation** — rewritten README, architecture diagram, screenshots, internship report, demo
  script, and these release notes.

### Added

- **Phase 10.1** — production README (architecture, features, environment, testing, deployment,
  security, limitations), Mermaid architecture diagram, application screenshots, internship report,
  demo script, and release notes.
- **Phase 10.0** — `render.yaml` (backend blueprint), `frontend/vercel.json` (SPA + Vite preset),
  `DEPLOYMENT.md`, `DB_STATEMENT_CACHE_SIZE` setting for Neon's PgBouncer endpoint.
- **Phase 9.10** — final k6 smoke/steady/ramp runs and `PHASE9_10_PERFORMANCE_REPORT.md`.
- **Phase 9.9** — `RequestContextMiddleware` (correlation id + structured access log),
  `RequestBodySizeLimitMiddleware` (413 on oversized bodies), `RateLimitMiddleware` (per-client bucket +
  stricter `/auth/login` bucket), CORS configuration, and escalations listing with SQL-level filtering,
  sorting and pagination.
- **Phase 9.8** — bounded thread pool for PyTorch inference (`run_in_inference_pool`), explicit
  connection-pool and server-side timeout configuration, and concurrency/timeout tests.
- **Phase 9.5–9.7** — k6 harness, performance indexes (migration `0005`), and `LATERAL` /
  `DISTINCT ON` latest-prediction query helpers.

### Changed

- README rewritten for production/internship quality (previously a feature overview only).
- Environment-variable documentation expanded to cover the Phase 9.8 / 9.9 / 10.0 settings.

### Fixed

- Dashboard and orders read latency and tail latency caused by connection starvation and
  latest-prediction window queries (resolved via SQL aggregates, `LATERAL`/`DISTINCT ON`, index and
  pool tuning).
- Duplicate-resolution integrity error on orders that already had a resolution record (guard now checks
  for *any* resolution record).
- Orphaned session state when the profile fetch failed right after login (token is now cleared).

### Security

- No secrets committed; `.env` is git-ignored and the app fails fast when `JWT_SECRET_KEY` is missing.
- Authorization is resolved from the database, not from JWT claims.
- Access tokens are never logged.

### Known limitations

See the [README → Known Limitations](../README.md#known-limitations). Notably: in-process rate limiting
(single instance), no refresh-token flow, and an optional LLM (deterministic fallback otherwise).

### Release verification

| Check | Result |
| :--- | :--- |
| Backend tests (pytest) | 130 passed |
| Backend lint (Ruff) | clean |
| Frontend tests (Vitest) | 18 passed |
| Frontend type-check + build | succeeds |
| Alembic | head `0005`, no drift |
| k6 performance | documented (20 RPS: 18.90 RPS, 0% errors) |
| Deployment | config committed; live deploy pending provider credentials |

---

## Commit history (highlights)

| Phase | Commit | Summary |
| :--- | :--- | :--- |
| 10.0 | `a59f3b1` | Add production deployment config (Neon, Render, Vercel) |
| 9.10 | `aa38044` | Validate performance with final k6 smoke/steady/ramp runs |
| 9.9 | `e02e6ff` | Harden API: request limits, rate limiting, correlation ids, escalations pagination |
| 9.8 | `31390e3` | Offload ML inference and harden DB pool/timeout configuration |
| 9.7 | `35d68ed` | Optimize latest-prediction SQL for dashboard and orders |
| 9.5 | `1995023` | Add k6 performance testing and load reports |
| 9.4 | `7b16267` | Optimize orders API filtering, sorting and pagination |
| 9.3 | `7052b60` | Optimize dashboard and escalation queries |
| 9.2 | `1429e8a` | Add database performance indexes |
| 8.5 | `d788f44` | Authentication integration testing and user provisioning |
| 8.4 | `81fd630` | Frontend authentication and RBAC |
| 7 | `e966c4b` | Complete testing; fix duplicate resolution bug |

For the complete history: `git log --oneline`.

---

## Versioning

`v1.0.0` is the first tagged release. The version identifiers in `pyproject.toml` and
`frontend/package.json` (`0.1.0`) are unrelated to the release tag and are left unchanged.
