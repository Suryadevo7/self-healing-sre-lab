// Synthetic checkout journey: browse -> add to cart -> checkout. Runs every minute.
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = __ENV.BASE_URL || 'http://localhost:8080';
const JSON_HDR = { headers: { 'Content-Type': 'application/json' }, tags: { journey: 'checkout' } };

export const options = {
  vus: 1,
  iterations: 5,
  tags: { testid: 'checkout-journey' },
  thresholds: { checks: ['rate>0.99'], 'http_req_duration{step:checkout}': ['p(95)<400'] },
};

export default function () {
  const user = `synthetic-${__VU}-${__ITER}`;
  const home = http.get(`${BASE}/`, { tags: { step: 'home' } });
  check(home, { 'home 200': (r) => r.status === 200 });

  const add = http.post(`${BASE}/api/cart`, JSON.stringify({ user, sku: 'sku-mug' }),
    Object.assign({}, JSON_HDR, { tags: { step: 'add_to_cart' } }));
  check(add, { 'add to cart 200': (r) => r.status === 200 });

  const co = http.post(`${BASE}/api/checkout`, JSON.stringify({ user }),
    Object.assign({}, JSON_HDR, { tags: { step: 'checkout' } }));
  check(co, {
    'checkout 200': (r) => r.status === 200,
    'checkout has order id': (r) => r.status === 200 && !!r.json('order_id'),
  });
  sleep(1);
}
