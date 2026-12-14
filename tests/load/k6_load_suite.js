// k6 Enterprise Load, Spike, Soak & Capacity Verification Suite for ShopEase
// Usage:
//   k6 run tests/load/k6_load_suite.js
//   k6 run -e BASE_URL=https://staging.shopease.example.com -e TARGET_VUS=1000 tests/load/k6_load_suite.js

import http from "k6/http";
import { check, group, sleep } from "k6";
import { Rate } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://127.0.0.1:8000";
const TARGET_VUS = Number(__ENV.TARGET_VUS || "100");
const BEARER_TOKEN = __ENV.BEARER_TOKEN || "";

export const server5xxRate = new Rate("server_5xx_rate");

export const options = {
  scenarios: {
    health_and_readiness: {
      executor: "constant-vus",
      vus: Math.max(5, Math.floor(TARGET_VUS * 0.1)),
      duration: "30s",
      exec: "healthCheck",
    },
    api_order_and_call_reads: {
      executor: "ramping-vus",
      startVUs: 1,
      stages: [
        { duration: "15s", target: Math.max(10, Math.floor(TARGET_VUS * 0.5)) },
        { duration: "30s", target: TARGET_VUS },
        { duration: "15s", target: 0 },
      ],
      exec: "orderAndCallReads",
    },
    voice_webhook_burst: {
      executor: "ramping-arrival-rate",
      startRate: 5,
      timeUnit: "1s",
      preAllocatedVUs: 20,
      maxVUs: Math.max(50, TARGET_VUS),
      stages: [
        { duration: "15s", target: 25 },
        { duration: "20s", target: 50 },
        { duration: "10s", target: 5 },
      ],
      exec: "voiceWebhookBurst",
    },
    auth_throttle_spike: {
      executor: "per-vu-iterations",
      vus: 10,
      iterations: 5,
      exec: "authThrottleProbe",
    },
  },
  thresholds: {
    server_5xx_rate: ["rate<0.01"],
    http_req_duration: ["p(95)<500", "p(99)<1200"],
  },
};

export function healthCheck() {
  const res = http.get(`${BASE_URL}/health/ready`);
  server5xxRate.add(res.status >= 500);
  check(res, {
    "health/ready returns 200": (r) => r.status === 200,
  });
  sleep(0.2);
}

export function orderAndCallReads() {
  const headers = BEARER_TOKEN ? { Authorization: `Bearer ${BEARER_TOKEN}` } : {};
  group("versioned read paths", () => {
    const ordersRes = http.get(`${BASE_URL}/api/v1/orders`, { headers });
    server5xxRate.add(ordersRes.status >= 500);
    check(ordersRes, {
      "orders 200 or 401 when no token": (r) => r.status === 200 || (!BEARER_TOKEN && r.status === 401),
    });

    const callsRes = http.get(`${BASE_URL}/api/v1/calls`, { headers });
    server5xxRate.add(callsRes.status >= 500);
    check(callsRes, {
      "calls 200 or 401 when no token": (r) => r.status === 200 || (!BEARER_TOKEN && r.status === 401),
    });
  });
  sleep(0.3);
}

export function voiceWebhookBurst() {
  const callSid = `CA_K6_${__VU}_${__ITER}_${Date.now()}`;
  const res = http.post(`${BASE_URL}/voice/incoming`, {
    CallSid: callSid,
    From: "+919876543210",
  });
  server5xxRate.add(res.status >= 500);
  check(res, {
    "voice webhook returns TwiML 200": (r) => r.status === 200 && r.body.includes("<Response>"),
  });
  http.post(`${BASE_URL}/voice/status`, {
    CallSid: callSid,
    CallStatus: "completed",
    CallDuration: "8",
  });
}

export function authThrottleProbe() {
  const res = http.post(
    `${BASE_URL}/api/v1/auth/login`,
    JSON.stringify({ username: "k6_nonexistent_probe", password: "WrongPassword!" }),
    { headers: { "Content-Type": "application/json" } }
  );
  server5xxRate.add(res.status >= 500);
  check(res, {
    "auth burst returns 401/423/429 without 5xx": (r) => [401, 423, 429].includes(r.status),
  });
}
