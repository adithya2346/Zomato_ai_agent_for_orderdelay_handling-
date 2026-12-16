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
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Frontend API base URL (configured in `frontend/.env.example`) |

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
