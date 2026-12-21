# Internship Project Report — Zomato OrderPulse

**Delivery Risk Intelligence & Autonomous Order-Resolution Agent**

| | |
| :--- | :--- |
| **Author** | Adithya cm |
| **Project** | Zomato OrderPulse |
| **Type** | Software-engineering internship project |
| **Focus areas** | Backend engineering, applied ML, full-stack development, security, performance |
| **Repository** | `Zomato-OrderPulse` (branch `main`) |

---

## 1. Abstract

Zomato OrderPulse is an end-to-end platform that predicts food-delivery risk and automates late-order
resolution. It forecasts delivery delay and SLA-breach probability with a PyTorch model, investigates
at-risk or complained orders with an AI agent, and resolves them through a **deterministic policy and
safety engine** that guarantees financial guardrails. Operators supervise the whole flow through a
real-time React console.

The project deliberately separates *prediction*, *recommendation*, and *authorization*: the ML model
predicts, the AI agent recommends, and only the deterministic policy engine authorizes any refund. This
separation is the central safety property of the system — an AI component can never directly move
money.

The result is a production-oriented application with JWT/RBAC security, database-level performance
optimization, load-tested scalability, containerized deployment, and a documented path to managed
cloud hosting.

## 2. Objectives

1. Build a realistic food-delivery risk-intelligence domain (orders, restaurants, riders, predictions,
   complaints, resolutions, escalations).
2. Train a dual-head PyTorch model (delay regression + SLA-breach classification).
3. Implement a deterministic policy engine enforcing refund safety rules.
4. Build an AI investigation agent with a provider-independent LLM client and deterministic fallback.
5. Deliver a full-stack operations console (React + TypeScript + Vite).
6. Secure the API with authentication, authorization, hardening, and observability.
7. Optimize the read path for scalability and validate it with load testing.
8. Package the system for Docker and document a cloud deployment.

## 3. Scope and Constraints

- **Simulated domain.** All telemetry, training data (25,000 synthetic records), refunds, notifications
  and rider alerts are synthetic. No real customer data, payments, or Zomato systems are used.
- **AI safety.** The AI agent is strictly read-only with respect to financial state; refunds and state
  changes are executed only by the deterministic policy/resolution services.
- **Financial guardrails.** Daily platform refund limit ₹5,000 and per-order limit ₹1,000 are hard
  invariants.
- **No secrets in source control.** All credentials come from the environment; the app fails fast when
  the JWT key is missing.

## 4. System Architecture

OrderPulse is a three-tier application.

```
Browser (React SPA)
        │  HTTPS + JWT bearer
        ▼
FastAPI service
  ├─ Middleware: CORS · rate limit · body-size · correlation id
  ├─ Auth/RBAC:  JWT (HS256) + Argon2id; roles resolved from the DB
  ├─ Routers:    orders · predictions · resolutions · agent · escalations · dashboard · policies
  ├─ Services:   deterministic policy engine · investigation agent · LLM client ·
  │              resolution/refund/notification/rider services
  └─ ML:         PyTorch dual-head model (bounded inference pool)
        │
        ▼
PostgreSQL 16 (orders · predictions · resolutions · investigations · escalations · users)
```

### 4.1 Layer responsibilities

| Layer | Responsibility |
| :--- | :--- |
| Presentation | Dashboard, orders, order detail, investigations, resolutions, analytics, admin |
| API | Validation, authorization, orchestration, error contracts |
| Domain services | Policy rules, investigation logic, resolution execution, simulated integrations |
| Data | Async SQLAlchemy ORM, Alembic migrations, optimized aggregate queries |
| ML | Feature preprocessing + dual-head PyTorch inference |

### 4.2 Key design decisions

- **Deterministic authorization.** The policy engine owns all financial decisions, satisfying the
  requirement that the AI cannot move money.
- **Provider-independent AI.** The LLM client supports `openai`, `gemini`, or a `deterministic_fallback`,
  so the agent is demonstrable and testable without an API key.
- **Authorization from the database.** Roles and `is_active` are re-read per request, so token claims
  can never grant stale privileges.

## 5. Technology Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | React 18, TypeScript 5.6, Vite 5, Tailwind CSS 3, TanStack Query 5, Recharts 2, Axios |
| Backend | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings |
| Data | SQLAlchemy 2.0 (async), asyncpg, PostgreSQL 16, Alembic |
| ML | PyTorch, scikit-learn, pandas, numpy, joblib |
| Security | PyJWT (HS256), argon2-cffi (Argon2id) |
| Quality | pytest, pytest-asyncio, Ruff, Vitest + Testing Library |
| Ops | Docker/Compose, k6, Nginx |

## 6. Implementation Summary (by phase)

| Phase | Deliverable |
| :--- | :--- |
| 1–2 | Backend foundation, database schema, ML model + predictions API |
| 3 | Deterministic policy & safety engine, resolutions |
| 4 | AI investigation agent, LLM client, audits |
| 5 | React operations console |
| 6 | Dockerization and local orchestration |
| 7 | Integration testing and hardening |
| 8 | JWT authentication, Argon2id, RBAC, operator provisioning |
| 9.1–9.4 | Dashboard/orders query optimization (SQL aggregation, filtering, sorting, pagination) |
| 9.5–9.7 | k6 performance testing; `LATERAL`/`DISTINCT ON` latest-prediction access |
| 9.8 | Backend concurrency: connection-pool/timeout budget, offloaded PyTorch inference |
| 9.9 | API hardening: rate limiting, body-size limits, correlation ids, structured logging |
| 9.10 | Final performance validation vs the Phase 9.5 baseline |
| 10.0 | Production deployment configuration (Neon + Render + Vercel) |
| 10.1 | Final release, documentation, screenshots, demo script, release notes |

## 7. Testing and Verification

| Area | Tooling | Result |
| :--- | :--- | :--- |
| Backend unit/integration | pytest | 130 passed |
| Backend lint | Ruff | clean |
| Frontend unit | Vitest + Testing Library | 18 passed |
| Frontend type-check + build | `tsc -b` + `vite build` | succeeds |
| Migrations | Alembic | head `0005`, no drift |
| End-to-end workflows | pytest E2E + manual console walkthrough | pass |
| Load | k6 smoke/steady/ramp | see below |

## 8. Performance Results

Measured with the committed k6 harness on a single Uvicorn worker against 50,000 orders.

| Metric (steady 20 RPS) | Phase 9.5 baseline | Phase 9.10 |
| :--- | ---: | ---: |
| Throughput | 8.31 RPS | **18.90 RPS** (+127%) |
| Error rate | 0.78% | **0.00%** |
| p50 latency | 15,692 ms | **440 ms** |
| p95 latency | 28,563 ms | **3,061 ms** |
| p99 latency | 31,465 ms | **4,072 ms** |

The gains came from consolidated SQL aggregates, `LATERAL`/`DISTINCT ON` latest-prediction access,
database-level pagination, and an explicit pool/timeout budget. A 50 RPS run intentionally documents
the saturation point of a single development worker and is **not** a production-capacity claim. Full
detail: `backend/perf/PHASE9_10_PERFORMANCE_REPORT.md`.

## 9. Security Review

- JWT (HS256) bearer authentication with Argon2id password hashing.
- RBAC (`admin` / `operations`) resolved from the database, not token claims.
- Per-client rate limiting with a stricter credential bucket.
- Request-body size limiting; CORS allow-list.
- Correlation ids and structured access logs; no secrets or tokens logged.
- Non-root container user; secrets only via environment.

## 10. Challenges and Resolutions

| Challenge | Resolution |
| :--- | :--- |
| Dashboard tail latency from many sequential queries | Consolidated into single-query SQL aggregates with `FILTER` |
| Latest-prediction-per-order join was a bottleneck | `LATERAL` (bounded lists) and `DISTINCT ON` (aggregates) with composite indexes (>95% faster) |
| CPU-bound PyTorch inference blocking the event loop | Offloaded to a bounded `ThreadPoolExecutor` |
| Connection-pool exhaustion under load | Explicit pool size, overflow, and server-side statement/idle timeouts |
| Duplicate refund attempts causing integrity errors | Idempotency-key + duplicate-resolution guard in `resolution_service` |
| Neon PgBouncer rejecting prepared statements | Added `DB_STATEMENT_CACHE_SIZE=0` as an asyncpg integer connect arg |

## 11. Learning Outcomes

- Designing an AI system where a deterministic component owns all irreversible actions.
- Applied async SQLAlchemy 2.0 and query-level performance engineering.
- Implementing secure authentication/authorization from first principles.
- Building and reading load-test evidence to drive optimization decisions.
- Packaging and documenting a full-stack application for real deployment.

## 12. Limitations and Future Work

- Two-factor authentication and refresh-token rotation.
- A shared (e.g. Redis) rate-limit store for multi-instance deployments.
- Real-time streaming (WebSocket) order updates.
- Automated golden-path E2E (Playwright) in CI.
- A/B evaluation of live LLM providers against the deterministic fallback.

## 13. Conclusion

Zomato OrderPulse meets its objective of a production-oriented, secure and well-tested risk-intelligence
and autonomous-resolution platform. The deterministic safety boundary, measured performance gains, and
complete documentation make it suitable as a capstone internship deliverable and a credible foundation
for further work.

---

### Appendix A — Mock dataset

Approximately 5,000 orders in the development database and 50,000 in the dedicated performance
database, with 6,852+ risk predictions and 1,200+ resolutions, across seeded restaurants and riders.

### Appendix B — Repository artifacts

`README.md`, `DEPLOYMENT.md`, `docs/screenshots/`, `docs/DEMO_SCRIPT.md`, `docs/RELEASE_NOTES.md`,
`backend/perf/PHASE9_10_PERFORMANCE_REPORT.md`, `docker-compose.yml`, `render.yaml`,
`frontend/vercel.json`.
