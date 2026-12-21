# Demonstration Script — Zomato OrderPulse

A guided walkthrough of the main workflows for a live demo, recorded video, or evaluation session.
Total run time: ~10–12 minutes.

---

## Preparation (before the session)

1. Start the stack:
   ```bash
   docker compose up -d --build
   ```
2. Confirm the backend is healthy:
   ```
   GET http://localhost:8000/api/v1/health  →  {"status":"healthy","database":"connected", ...}
   ```
3. Ensure two operators are provisioned (via `python -m app.db_seed`):
   - an **admin** account (full access), and
   - an **operations** account (no administration access).
4. Open http://localhost:5173.

> **Talking point:** All data is synthetic — the demo uses a locally seeded dataset of thousands of
> orders, not real customer data.

---

## 1. Authentication and RBAC (2 min)

1. Land on the **Sign in** page. Attempt a login with a wrong password → observe the inline error.
2. Sign in with the **operations** account.
   - Note that the sidebar shows operational pages but **no Administration** entry.
3. Demonstrate that a protected API call without a token is rejected:
   ```powershell
   curl.exe -i http://localhost:8000/api/v1/orders
   # → 401 Unauthorized
   ```
4. **Talking point:** Roles are re-read from the database on every request, so deactivating an account
   or changing a role takes effect immediately — the token's role claim is never trusted.

## 2. Operations Overview (1.5 min)

1. Open **Overview**.
   - Point out the KPI tiles: total/active/delayed/high-risk orders, refunds and credits, AI
     investigations, pending escalations.
   - Point out the **Delivery Delay Distribution** and **Order Risk Tier Breakdown** charts.
   - Point out **Recent Order Activity** — live, backend-driven rows.
2. Click **Simulate 5 Live Orders** and watch the KPIs refresh.
   - **Talking point:** Simulated orders are created, scored by the PyTorch model, and persisted.

## 3. Live Order Monitoring (2 min)

1. Open **Live Orders**.
   - Show the table: order id, restaurant, customer, rider, status, predicted delay, latest breach
     probability, risk level.
2. Use **search** (order code / customer / restaurant / rider), the **status** filter, and the
   **risk level** filter.
3. Click a column header to **sort**; change pages with **Previous/Next**.
   - **Talking point:** Filtering, sorting and pagination are executed in SQL, so the table stays fast
     as the dataset grows to tens of thousands of orders.

## 4. Order Detail Console (1.5 min)

1. Click any order row.
   - Show the header (order code, status, risk tier, customer, total).
   - Show the **PyTorch Risk Prediction** card (predicted delay, SLA-breach probability), the
     **Restaurant & Kitchen** and **Rider & Transit** cards.
   - Show the **Policy-Validated Resolution** card and the **AI Investigations / Notifications**
     sections.
2. Click **Run AI Investigation**.
   - **Talking point:** The agent gathers database evidence, proposes an action, and validates it
     against the policy engine. If no LLM key is configured it uses a deterministic fallback — the
     demo always works.

## 5. AI Investigation Console (1.5 min)

1. Open **AI Agent Console**.
2. In **New Investigation**, pick an order, choose a complaint category and severity, optionally type a
   customer complaint, and click **Investigate Order**.
3. In **Investigation History**, show the identified issue, recommended action, confidence and status.
   - **Talking point:** AI recommendations are advisory. Financial amounts are re-checked by the
     deterministic policy engine before any refund.

## 6. Resolutions, Escalations and Safety (2 min)

1. Open **Resolutions & Alerts**.
2. On **Refunds & Credits**, show approved actions and `perf-txn-*` transaction references.
3. Switch to **Pending Escalations** and **approve or reject** one.
   - Show that a rejected escalation zeroes the refund.
   - **Talking point:** Human-in-the-loop override is fully audited; the daily ₹5,000 and per-order
     ₹1,000 limits are hard guards.
4. Show the **Rider Alerts** and **Policy Rules** tabs.

## 7. Analytics and ML (1 min)

1. Open **Analytics & ML**.
   - Show the model metrics (delay MAE/R², accuracy, F1, ROC-AUC, Brier) and the restaurant kitchen-load
     / rider-speed charts.
   - **Talking point:** Metrics are evaluated on a synthetic data split and do not represent Zomato
     accuracy.

## 8. Administration (RBAC contrast) (1 min)

1. Still signed in as **operations**, navigate directly to `/admin`.
   - It is not in the sidebar, and the route is guarded.
   - Optionally call an admin-only endpoint and show `403 Forbidden`.
2. Sign out, sign in as **admin**, open **Administration**.
   - Show the role-access matrix and the **Policy Rules** table (caps and statuses).

## 9. Closing (30 s)

- Recap: prediction (PyTorch) → recommendation (AI agent) → authorization (deterministic policy) →
  human override (escalations) → observability (dashboard).
- Mention performance: throughput ≥ 2× and p50 latency ≥ 35× lower than the Phase 9.5 baseline at
  20 RPS (see `backend/perf/PHASE9_10_PERFORMANCE_REPORT.md`).

---

## Fallback checks (if something fails live)

| Symptom | Quick check |
| :--- | :--- |
| Blank dashboard | `GET /api/v1/health` → is `database: connected`? |
| 401 on every call | Token cleared — sign in again |
| No ML risk values | Model artifacts missing → `/predictions` returns 503 |
| AI text is templated | No LLM key set → deterministic fallback is working as designed |
