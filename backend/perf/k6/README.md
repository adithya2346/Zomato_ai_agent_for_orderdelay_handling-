# k6 load tests (Phase 9.5)

Black-box load testing for the three read-heavy endpoints optimised in Phase 9.
No backend, frontend, or database schema code is involved.

| File | Purpose |
| --- | --- |
| `load_test.js` | Main load generator for `GET /api/v1/dashboard/summary`, `GET /api/v1/orders`, `GET /api/v1/escalations`. Captures p50/p95/p99, throughput, and error rate. |
| `smoke.js` | Pre-flight check (1 VU, 1 iteration) that the three endpoints return 200 and the expected response shape. Run this first so a broken endpoint is never mistaken for a slow one. |
| `results/` | JSON summaries written by `load_test.js` (one file per run). |

## Prerequisites

- Docker (the official `grafana/k6` image is used; no local k6 install required).
- A running OrderPulse backend reachable from the host, with an activated operator
  account. Provision one via `python -m app.db_seed` using `SEED_ADMIN_*` /
  `SEED_OPERATIONS_*` (or use an existing account), and pass its credentials as
  `PERF_EMAIL` / `PERF_PASSWORD`.

## Why `host.docker.internal`

The backend listens on the host at `http://localhost:8000`. Inside the k6
container that host is not `localhost`, so the container is given a mapping from
`host.docker.internal` to the host gateway:

```
--add-host=host.docker.internal:host-gateway
```

`getaddrinfo` then resolves `host.docker.internal` to the host, and `BASE_URL`
stays `http://host.docker.internal:8000`.

## Run

Smoke check first (fast):

```powershell
docker run --rm -i `
  --add-host=host.docker.internal:host-gateway `
  -v "C:/Users/adith/Desktop/Zomato-OrderPulse/backend/perf/k6:/scripts" `
  -e BASE_URL=http://host.docker.internal:8000 `
  -e PERF_EMAIL=perf-admin@orderpulse.local `
  -e PERF_PASSWORD=<perf user password> `
  grafana/k6 run /scripts/smoke.js
```

Then the load test (steady 20 rps for 60s):

```powershell
docker run --rm -i `
  --add-host=host.docker.internal:host-gateway `
  -v "C:/Users/adith/Desktop/Zomato-OrderPulse/backend/perf/k6:/scripts" `
  -e BASE_URL=http://host.docker.internal:8000 `
  -e DURATION=60s `
  -e RATE=20 `
  -e MODE=steady `
  -e PERF_EMAIL=perf-admin@orderpulse.local `
  -e PERF_PASSWORD=<perf user password> `
  grafana/k6 run /scripts/load_test.js
```

Use `-e MODE=ramp` to ramp from a quarter of `RATE` up to `RATE` and back down.
A single JSON summary is written to `results/<MODE>_r<RATE>.json` (override the
name with `-e RESULT_NAME=<name>`).

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `BASE_URL` | `http://host.docker.internal:8000` | Backend origin. |
| `DURATION` | `60s` | Steady-state duration (e.g. `30s`, `2m`). |
| `MODE` | `steady` | `steady` or `ramp`. |
| `RATE` | `20` | Target requests/second. |
| `W_DASH` / `W_ORD` | `0.4` / `0.4` | Traffic weight for dashboard / orders; escalations receive the remainder. |
| `PERF_EMAIL` | `perf-admin@orderpulse.local` | Login email used by `setup()`. |
| `PERF_PASSWORD` | *(required)* | Login password. No default - pass it with `-e PERF_PASSWORD=<value>`. |
| `RESULT_NAME` | `<mode>_r<rate>` | Output file basename under `results/`. |

## Captured metrics

Per endpoint (`dashboard`, `orders`, `escalations`): `count`, `avg`, `min`,
`p50`, `p90`, `p95`, `p99`, `max` latency in ms, plus `error_rate`.

Overall: `total_requests`, `throughput_rps`, `error_rate`, `checks_pass_rate`,
and `http_req_duration` avg/p50/p95/p99.

Thresholds (non-zero exit on breach): `http_req_failed < 1%` and `checks pass
rate > 99%`.
