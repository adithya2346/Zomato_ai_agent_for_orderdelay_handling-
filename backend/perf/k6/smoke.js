// Phase 9.5 smoke check: verifies the benchmarked endpoints return 200 and a
// response contract before any load is applied. Run it before the steady/ramp
// scenarios so a broken endpoint is never mistaken for a slow one.
//
//   docker run --rm -i --add-host=host.docker.internal:host-gateway \
//     -v "<abs>/backend/perf/k6:/scripts" -e BASE_URL=http://host.docker.internal:8000 \
//     -e PERF_EMAIL=perf-admin@orderpulse.local -e PERF_PASSWORD=<perf user password> \
//     grafana/k6 run /scripts/smoke.js

import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL || 'http://host.docker.internal:8000';
const API = `${BASE}/api/v1`;
const EMAIL = __ENV.PERF_EMAIL || 'perf-admin@orderpulse.local';
const PASSWORD = __ENV.PERF_PASSWORD || '';

export const options = {
  vus: 1,
  iterations: 1,
};

export default function () {
  if (!PASSWORD) {
    throw new Error('PERF_PASSWORD is required - pass it with -e PERF_PASSWORD=<value>');
  }
  const login = http.post(`${API}/auth/login`, JSON.stringify({ email: EMAIL, password: PASSWORD }), {
    headers: { 'Content-Type': 'application/json' },
  });
  check(login, { 'login 200': (r) => r.status === 200 });
  const token = login.json('access_token');
  check(token, { 'token present': (t) => typeof t === 'string' && t.length > 0 });
  const headers = { Authorization: `Bearer ${token}` };

  const dash = http.get(`${API}/dashboard/summary`, { headers });
  check(dash, {
    'dashboard 200': (r) => r.status === 200,
    'dashboard has kpis': (r) => r.json('kpis.total_orders') !== undefined,
    'dashboard has charts': (r) => r.json('charts.risk_distribution') !== undefined,
  });

  const orders = http.get(`${API}/orders?page=1&page_size=20`, { headers });
  check(orders, {
    'orders 200': (r) => r.status === 200,
    'orders has items+total': (r) => Array.isArray(r.json('items')) && r.json('total') !== undefined,
  });

  const esc = http.get(`${API}/escalations`, { headers });
  check(esc, { 'escalations 200': (r) => r.status === 200 });
}
