# Zomato OrderPulse — Phase 7 Testing Report

**Date:** 2026-12-21
**Scope:** Comprehensive testing of the existing application (Phases 1–6). No rebuilds, no new features, no deployment.
**Baseline commit:** `c6a4356` (branch `main`)

---

## 1. Environment Verified

| Component | Status | Detail |
| --- | --- | --- |
| PostgreSQL (application DB) | ✅ Healthy | Docker `orderpulse-postgres` on `localhost:5433` → 5432/tcp |
| Backend runtime | ✅ OK | Python 3.11, FastAPI, SQLAlchemy 2.x async, PyTorch 2.9.1+cpu |
| ML artifacts | ✅ Present | `delivery_risk_model.pt`, `preprocessor.joblib`, `metrics_report.json` (untouched) |
| Frontend runtime | ✅ OK | React 18 + TS + Vite 5, Node via npm |
| Git working tree | ✅ Clean at start | `c6a4356`, in sync with `origin/main` |

---

## 2. Backend Testing

### 2.1 Test suite execution
```
cd backend
.venv\Scripts\python.exe -m pytest -q
```
**Result: 19 passed in 83.74s** (18 pre-existing + 1 new regression test).

### 2.2 Lint
```
.venv\Scripts\python.exe -m ruff check app tests
```
**Result: All checks passed!**

### 2.3 Coverage by area

| Suite | Tests | Result | Covers |
| --- | --- | --- | --- |
| `test_health_and_db.py` | 4 | ✅ Pass | Health endpoint, DB connectivity, schema/seed |
| `test_ml_and_predictions.py` | 4 | ✅ Pass | ML model load, inference, `/predictions/score`, metrics |
| `test_policy_and_resolutions.py` | 5 | ✅ Pass | Policy engine limits/daily cap, refund safety, execute, idempotency, duplicate lock, refund summary, **new regression** |
| `test_agent_investigations.py` | 4 | ✅ Pass | AI investigation workflow, deterministic fallback, read-only guarantee |
| `test_e2e_workflows.py` | 2 | ✅ Pass | End-to-end order → prediction → investigation → resolution flows |

**Policy & refund safety rules verified:** per-order cap, requested-amount escalation, daily refund limit, Gold credit cap, 30-day duplicate custor guarantee, duplicate `transaction_ref` prevention.

---

## 3. Frontend Testing

| Check | Command | Result |
| --- | --- | --- |
| Unit/component test | `npm test` | ✅ 1 passed (dashboard renders KPIs + recent orders from API) |
| TypeScript type check | `tsc -b` (via `npm run build`) | ✅ No type errors |
| Production build | `npm run build` | ✅ Built in 45.25s, 2293 modules transformed |
| Bundle output | — | `index.js` 744.32 kB (gzip 212.97 kB), `index.css` 22.47 kB |

Non-blocking notes:
- Vite reports "chunks larger than 500 kB" — performance advisory, not an error.
- Vitest stderr contains React Router v7 future-flag warnings and Recharts `width(0)/height(0)` warnings from jsdom (no layout engine). Neither affects test outcomes.

### Six pages reviewed
`DashboardPage`, `OrdersPage`, `OrderDetailPage`, `InvestigationsPage`, `ResolutionsPage`, `AnalyticsPage` — all render valid JSX, use consistent state views (Loading/Error/Empty), and consume the typed API client. No broken components or invalid hooks found.

### API integration alignment
- `API_BASE_URL` = `VITE_API_BASE_URL || http://localhost:8000/api/v1` ✅ matches backend prefix `/api/v1`.
- Client methods map 1:1 to backend routes; request/response shapes match `types/api.ts` and backend Pydantic schemas.

---

## 4. Integration Testing (Live smoke test vs. running API)

| Check | Result |
| --- | --- |
| `GET /health` (DB connected) | ✅ |
| `GET /policies` (6 seeded rules) | ✅ |
| `GET /predictions/metrics` (`v1.0.0-synthetic`) | ✅ |
| `GET /dashboard/summary` (KPIs present) | ✅ |
| `POST /orders/simulate` | ✅ 200 |
| `GET /orders` | ✅ paginated items |
| CORS preflight from `http://localhost:5173` | ✅ `access-control-allow-origin` returned |
| `POST /agent/investigate` | ✅ 200, `provider=deterministic_fallback`, `used_fallback=True` |
| `POST /resolutions/execute` | ✅ `status=executed`, `tx=SIM-TXN-21-...` |
| `GET /resolutions/refunds/{id}` | ✅ notifications=1, rider_alerts=1, audit_logs=2 |

**AI agent fallback:** With no `OPENAI_API_KEY` configured, the provider-independent LLM service correctly degrades to the deterministic rule-based recommender, and the recommendation is still re-validated read-only by the Policy Engine. ✅

**Simulated refunds / notifications / rider alerts:** Confirmed generated and persisted on the refund summary endpoint. ✅

---

## 5. Bugs Found & Fixed

### Bug #1 — HTTP 500 on re-resolution of an order with a `rejected` resolution
- **File:** [resolution_service.py](file:///c:/Users/adith/Desktop/Zomato-OrderPulse/backend/app/services/resolution_service.py#L143-L158)
- **Symptom:** A second `POST /resolutions/execute` on the same order (different `idempotency_key`) where the first resolution had `status="rejected"` raised `IntegrityError: duplicate key value violates unique constraint "resolutions_order_id_key"` → HTTP 500.
- **Root cause:** `resolutions.order_id` is `unique=True`, but the duplicate-resolution guard only short-circuited for statuses `{executed, escalated}`, so a `rejected` row fell through and attempted a second insert.
- **Fix:** Broadened the guard to block on **any** existing resolution (`ctx.existing_resolution is not None`), returning the prior resolution idempotently and recording a `duplicate_blocked` audit entry. This matches the schema's one-resolution-per-order design and preserves all existing behavior.
- **Regression test added:** `test_rejected_resolution_reexecution_is_idempotent_not_500` in [test_policy_and_resolutions.py](file:///c:/Users/adith/Desktop/Zomato-OrderPulse/backend/tests/test_policy_and_resolutions.py#L301-L342).

**Files changed (Phase 7):**
```
backend/app/services/resolution_service.py   | 9 +++---
backend/tests/test_policy_and_resolutions.py | 44 +++++++++++++++++++
```
No other functionality was modified or removed.

---

## 6. Final Verification (post-fix)

| Check | Result |
| --- | --- |
| Backend `pytest` | ✅ 19 passed |
| Backend `ruff` | ✅ All checks passed |
| Frontend `npm test` | ✅ 1 passed |
| Frontend `npm run build` (tsc + vite) | ✅ Built successfully |
| Live integration smoke | ✅ Core endpoints, CORS, ML, agent fallback, refunds/alerts all healthy |
| ML artifacts | ✅ Unchanged |

---

## 7. Remaining Notes / Non-Blocking Items

1. **LLM provider not configured** — `OPENAI_API_KEY` is empty, so the agent always uses the deterministic fallback. This is supported by design (provider-independent) and is not a blocker.
2. **Frontend bundle > 500 kB** — Vite advisory only; code-splitting is a future optimization, not a defect.
3. **Dashboard summary loads all orders/resolutions/investigations in memory** — a scalability consideration for large datasets, not a correctness bug; intentionally left unchanged to avoid unnecessary modifications.
4. **No standalone ESLint script** — type safety is enforced via `tsc`; no lint script is defined in `package.json`. Not a blocker.

---

## 8. Conclusion

All executable tests pass, the production build succeeds, and live integration across frontend↔backend↔PostgreSQL↔ML↔agent is verified. One genuine bug (duplicate-resolution 500) was fixed with a targeted change and a regression test. No blockers remain.
