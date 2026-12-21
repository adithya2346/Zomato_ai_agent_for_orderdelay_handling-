# Phase 9.10 — Final Testing & Performance Validation Report

Comparison of the Phase 9 read-path against the Phase 9.5 baseline, measured with
the committed k6 harness (`backend/perf/k6/load_test.js`) on the Phase 9.10
build. Raw summaries are stored under `backend/perf/k6/results/`.

## Test environment

| Item | Value |
| --- | --- |
| Backend | FastAPI + Uvicorn, **single worker** (`--workers 1`) |
| Data layer | SQLAlchemy 2.0 async + asyncpg, pool `size=10`, `max_overflow=20` |
| ML | PyTorch inference offloaded to a bounded thread pool (`ml_inference_max_workers=2`) |
| Database | PostgreSQL 16 (Docker), dedicated `orderpulse_perf` DB with **50,000 orders** |
| Load generator | k6 (`grafana/k6`) in Docker, reaching the host via `host.docker.internal:8000` |
| Traffic mix | dashboard 40% / orders 40% / escalations 20% |
| Rate limiting | disabled for the capacity runs (`RATE_LIMIT_ENABLED=false`) so the measurement reflects raw backend capacity, not the in-process limiter |
| Host | local Windows development machine (Docker Desktop) |

All three read endpoints require a Bearer token; `setup()` logs in once per run
and the VUs reuse the token, so no credential is embedded in the scripts.

## Results

### Smoke (correctness pre-flight)

`perf/k6/smoke.js` — 1 VU, 1 iteration: **8/8 checks passed**, HTTP 0% errors,
median request latency 94 ms. Confirms the three endpoints return 200 with the
expected contract before any load is applied.

### Steady state @ 20 RPS (60 s) — before vs after

| Metric | Phase 9.5 baseline | Phase 9.10 | Change |
| --- | ---: | ---: | ---: |
| Throughput | 8.31 RPS | **18.90 RPS** | +127% |
| Error rate | 0.78% | **0.00%** | — |
| Checks pass rate | 99.17% | **100%** | — |
| Latency p50 | 15,692 ms | **440 ms** | 35.7× faster |
| Latency p95 | 28,563 ms | **3,061 ms** | 9.3× faster |
| Latency p99 | 31,465 ms | **4,072 ms** | 7.7× faster |

Per-endpoint p50 / p95 (ms):

| Endpoint | Phase 9.5 p50 / p95 | Phase 9.10 p50 / p95 |
| --- | --- | --- |
| dashboard | 17,181 / 28,801 | **386 / 3,347** |
| orders | 14,685 / 28,511 | **621 / 3,111** |
| escalations | 15,085 / 27,307 | **65 / 1,960** |

### Ramp @ 20 RPS (ramp-up 30 s, hold 60 s, ramp-down 10 s) — before vs after

| Metric | Phase 9.5 baseline | Phase 9.10 | Change |
| --- | ---: | ---: | ---: |
| Throughput | 11.04 RPS | **16.72 RPS** | +51% |
| Error rate | 0.24% | **0.00%** | — |
| Latency p50 | 9,125 ms | **244 ms** | 37× faster |
| Latency p95 | 21,327 ms | **590 ms** | 36× faster |
| Latency p99 | 27,774 ms | **875 ms** | 32× faster |

### Steady state @ 50 RPS (60 s) — overload probe

| Metric | Value |
| --- | ---: |
| Throughput achieved | 9.54 RPS |
| Error rate | 49.9% |
| Latency p50 | 20,638 ms |
| Latency p95 | 60,001 ms (k6 request timeout) |

At 50 RPS the **single-worker development instance saturates**: latency balloons
and roughly half the requests time out. This is an intentionally overloaded run
and is **not** a statement of production capacity.

## Analysis

- The Phase 9.6/9.7/9.8 changes (consolidated SQL aggregates, `LATERAL`/`DISTINCT ON`
  latest-prediction access, bounded inference pool, explicit pool/timeout ceilings)
  removed the connection-starvation tail that dominated the Phase 9.5 baseline.
- At 20 RPS the system is now comfortably within capacity: p50 drops from seconds
  to sub-second, p99 stays under ~4 s, and the error rate is zero.
- The saturation knee for a **single Uvicorn worker** on this host lies between
  20 and 50 RPS. Production sizing should scale horizontally via `WEB_CONCURRENCY`
  (see `backend/Dockerfile`) while keeping
  `WEB_CONCURRENCY × (DB_POOL_SIZE + DB_MAX_OVERFLOW) < PostgreSQL max_connections`
  (Phase 9.8 pool math), and run PostgreSQL on managed hardware rather than a
  shared Docker Desktop VM.

## Conclusion

The Phase 9 read path is verified against the Phase 9.5 baseline with a large,
reproducible improvement (throughput ≥ 2× and p50 latency ≥ 35× lower at 20 RPS,
zero errors). The committed k6 harness and the raw JSON summaries under
`backend/perf/k6/results/` (prefix `phase910_`) make the numbers reproducible.
