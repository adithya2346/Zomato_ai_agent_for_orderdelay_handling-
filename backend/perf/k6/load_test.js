// Phase 9.5 - k6 load test for the read-heavy endpoints optimised in Phase 9:
//   GET /api/v1/dashboard/summary
//   GET /api/v1/orders
//   GET /api/v1/escalations
//
// All three endpoints require a Bearer token, so setup() logs in once per test
// run and every VU reuses the returned token. No backend/frontend or schema code
// is touched by this harness - it is a pure black-box load generator.
//
// ---------------------------------------------------------------------------
// How to run (Docker + host.docker.internal)
// ---------------------------------------------------------------------------
// k6 does not need to be installed locally: the official image is used. The
// backend listens on the host at localhost:8000, so the container reaches it via
// host.docker.internal, which is mapped to the host with --add-host. This folder
// is mounted at /scripts so results are written back to ./results.
//
//   docker run --rm -i \
//     --add-host=host.docker.internal:host-gateway \
//     -v "<abs path>/backend/perf/k6:/scripts" \
//     -e BASE_URL=http://host.docker.internal:8000 \
//     -e DURATION=60s \
//     -e RATE=20 \
//     -e MODE=steady \
//     -e PERF_EMAIL=perf-admin@orderpulse.local \
//     -e PERF_PASSWORD=<perf user password> \
//     grafana/k6 run /scripts/load_test.js
//
// On Windows PowerShell use forward slashes in the mount path, e.g.
//   -v "C:/Users/adith/Desktop/Zomato-OrderPulse/backend/perf/k6:/scripts"
//
// Configurable environment variables (all optional):
//   BASE_URL       backend origin (default http://host.docker.internal:8000)
//   DURATION       steady-state duration, e.g. 30s / 2m (default 60s)
//   MODE           steady | ramp (default steady)
//   RATE           target requests/second (default 20)
//   W_DASH/W_ORD   traffic weight for dashboard / orders; escalations get the rest
//   PERF_EMAIL     seeding account email (default perf-admin@orderpulse.local)
//   PERF_PASSWORD  seeding account password
//   RESULT_NAME    output file basename under /scripts/results (default <mode>_r<rate>)
//
// Before applying load, run smoke.js (1 VU, 1 iteration) to confirm the three
// endpoints return 200 and the expected response contract.

import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://host.docker.internal:8000';
const API = `${BASE}/api/v1`;
const EMAIL = __ENV.PERF_EMAIL || 'perf-admin@orderpulse.local';
const PASSWORD = __ENV.PERF_PASSWORD || '';

const MODE = __ENV.MODE || 'steady'; // steady | ramp
const RATE = Number(__ENV.RATE || 20); // target requests / second
const DURATION = __ENV.DURATION || '60s';

// Realistic traffic mix: dashboard and order list are the heaviest views, so
// they dominate; escalations is a lighter ops screen and receives the remainder.
const W_DASH = Number(__ENV.W_DASH || 0.4);
const W_ORD = Number(__ENV.W_ORD || 0.4);

// --- Per-endpoint metrics (latency Trend + failure Rate + error Counter) ---
const tDash = new Trend('ep_dashboard_ms', true);
const tOrd = new Trend('ep_orders_ms', true);
const tEsc = new Trend('ep_escalations_ms', true);
const fDash = new Rate('ep_dashboard_failed');
const fOrd = new Rate('ep_orders_failed');
const fEsc = new Rate('ep_escalations_failed');
const eDash = new Counter('ep_dashboard_errors');
const eOrd = new Counter('ep_orders_errors');
const eEsc = new Counter('ep_escalations_errors');

const preVUs = Math.max(10, RATE * 2);
const maxVUs = Math.max(50, RATE * 8);

// Arrival-rate scenarios keep the offered load constant regardless of latency
// (an open model), which is what exposes the queueing tail under saturation.
const scenarios =
  MODE === 'ramp'
    ? {
        bench: {
          executor: 'ramping-arrival-rate',
          startRate: Math.max(1, Math.round(RATE / 4)),
          timeUnit: '1s',
          stages: [
            { target: RATE, duration: '30s' },
            { target: RATE, duration: DURATION },
            { target: 0, duration: '10s' },
          ],
          preAllocatedVUs: preVUs,
          maxVUs: maxVUs,
        },
      }
    : {
        bench: {
          executor: 'constant-arrival-rate',
          rate: RATE,
          timeUnit: '1s',
          duration: DURATION,
          preAllocatedVUs: preVUs,
          maxVUs: maxVUs,
        },
      };

export const options = {
  scenarios,
  // Emit count/min/median/percentiles for every Trend so the JSON summary is
  // complete without having to remember --summary-trend-stats on the CLI.
  summaryTrendStats: ['count', 'avg', 'min', 'med', 'max', 'p(50)', 'p(90)', 'p(95)', 'p(99)'],
  thresholds: {
    // Hard gates: <1% failed HTTP responses and >99% of contract checks passing.
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
};

export function setup() {
  if (!PASSWORD) {
    throw new Error('PERF_PASSWORD is required - pass it with -e PERF_PASSWORD=<value>');
  }
  const res = http.post(
    `${API}/auth/login`,
    JSON.stringify({ email: EMAIL, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' }, tags: { endpoint: 'login' } },
  );
  if (res.status !== 200) {
    throw new Error(`login failed: status=${res.status} body=${res.body}`);
  }
  return { token: res.json('access_token') };
}

// --- Realistic, randomised request patterns ---------------------------------
const ORDER_SIZES = [15, 25, 50, 100];
const ORDER_SORTS = [
  'created_at',
  'predicted_delay_mins',
  'sla_breach_prob',
  'order_total',
  'elapsed_mins',
];
const RISK_TIERS = ['low', 'medium', 'high', 'critical'];
const STATUSES = ['delivered', 'in_transit', 'delayed', 'preparing'];
const SEARCHES = ['PERF-', 'ZOM-', 'CUST-'];

function pick(arr) {
  return arr[Math.floor(Math.random() * arr.length)];
}

function hitDashboard(headers) {
  const res = http.get(`${API}/dashboard/summary`, { headers, tags: { endpoint: 'dashboard' } });
  tDash.add(res.timings.duration);
  const ok = check(res, {
    'dashboard 200': (r) => r.status === 200,
    'dashboard has kpis': (r) => typeof r.json('kpis.total_orders') === 'number',
    'dashboard has charts': (r) => Array.isArray(r.json('charts.risk_distribution')),
  });
  fDash.add(!ok);
  if (!ok) eDash.add(1);
}

function hitOrders(headers) {
  const size = pick(ORDER_SIZES);
  const sort = pick(ORDER_SORTS);
  const dir = Math.random() < 0.5 ? 'asc' : 'desc';
  let url = `${API}/orders?page=${1 + Math.floor(Math.random() * 3)}&page_size=${size}&sort_by=${sort}&sort_dir=${dir}`;
  const roll = Math.random();
  if (roll < 0.15) url += `&order_status=${pick(STATUSES)}`;
  else if (roll < 0.25) url += `&risk_tier=${pick(RISK_TIERS)}`;
  else if (roll < 0.35) url += `&search=${pick(SEARCHES)}`;

  const res = http.get(url, { headers, tags: { endpoint: 'orders' } });
  tOrd.add(res.timings.duration);
  const ok = check(res, {
    'orders 200': (r) => r.status === 200,
    'orders has items': (r) => Array.isArray(r.json('items')),
    'orders has total': (r) => typeof r.json('total') === 'number',
  });
  fOrd.add(!ok);
  if (!ok) eOrd.add(1);
}

function hitEscalations(headers) {
  const roll = Math.random();
  const suffix =
    roll < 0.3 ? '?decision=pending' : roll < 0.5 ? '?decision=approved' : roll < 0.6 ? '?decision=rejected' : '';
  const res = http.get(`${API}/escalations${suffix}`, { headers, tags: { endpoint: 'escalations' } });
  tEsc.add(res.timings.duration);
  const ok = check(res, {
    'escalations 200': (r) => r.status === 200,
    'escalations is list': (r) => Array.isArray(r.json()),
  });
  fEsc.add(!ok);
  if (!ok) eEsc.add(1);
}

export default function (data) {
  const headers = { Authorization: `Bearer ${data.token}` };
  const r = Math.random();
  if (r < W_DASH) hitDashboard(headers);
  else if (r < W_DASH + W_ORD) hitOrders(headers);
  else hitEscalations(headers);
}

// --- Summary: p50/p95/p99, throughput and error rate ------------------------
function stat(data, name, key) {
  const m = data.metrics[name];
  if (!m || m.values[key] === undefined) return null;
  return m.values[key];
}

function endpointSummary(data, trend, failRate, errs) {
  const rate = stat(data, failRate, 'rate');
  const count = stat(data, trend, 'count');
  return {
    count,
    avg_ms: stat(data, trend, 'avg'),
    min_ms: stat(data, trend, 'min'),
    p50_ms: stat(data, trend, 'p(50)'),
    p90_ms: stat(data, trend, 'p(90)'),
    p95_ms: stat(data, trend, 'p(95)'),
    p99_ms: stat(data, trend, 'p(99)'),
    max_ms: stat(data, trend, 'max'),
    error_rate: rate,
    errors: rate !== null && count !== null ? Math.round(rate * count) : stat(data, errs, 'count'),
  };
}

export function handleSummary(data) {
  const out = {
    mode: MODE,
    target_rate_rps: RATE,
    duration: DURATION,
    base_url: BASE,
    weights: {
      dashboard: W_DASH,
      orders: W_ORD,
      escalations: Number((1 - W_DASH - W_ORD).toFixed(4)),
    },
    endpoints: {
      dashboard: endpointSummary(data, 'ep_dashboard_ms', 'ep_dashboard_failed', 'ep_dashboard_errors'),
      orders: endpointSummary(data, 'ep_orders_ms', 'ep_orders_failed', 'ep_orders_errors'),
      escalations: endpointSummary(data, 'ep_escalations_ms', 'ep_escalations_failed', 'ep_escalations_errors'),
    },
    overall: {
      total_requests: stat(data, 'http_reqs', 'count'),
      throughput_rps: stat(data, 'http_reqs', 'rate'),
      error_rate: stat(data, 'http_req_failed', 'rate'),
      checks_pass_rate: stat(data, 'checks', 'rate'),
      duration_avg_ms: stat(data, 'http_req_duration', 'avg'),
      duration_p50_ms: stat(data, 'http_req_duration', 'p(50)'),
      duration_p95_ms: stat(data, 'http_req_duration', 'p(95)'),
      duration_p99_ms: stat(data, 'http_req_duration', 'p(99)'),
    },
  };
  const name = __ENV.RESULT_NAME || `${MODE}_r${RATE}`;
  return {
    [`/scripts/results/${name}.json`]: JSON.stringify(out, null, 2),
    stdout: `RESULT ${name}: ${JSON.stringify(out.overall)}\n`,
  };
}
