import assert from "node:assert/strict";
import test from "node:test";

import { createBackendReadiness } from "../src/lib/backendReadiness.js";

const noDelay = async () => {};

test("marks backend ready when the first health check returns 200", async () => {
  let calls = 0;
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    fetchImpl: async () => {
      calls += 1;
      return { status: 200 };
    },
    sleepImpl: noDelay,
  });

  const result = await readiness.start();

  assert.equal(calls, 1);
  assert.equal(result.status, "ready");
});

test("retries through a delayed cold start using progressive intervals", async () => {
  let calls = 0;
  const delays = [];
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    fetchImpl: async () => {
      calls += 1;
      return { status: calls < 3 ? 503 : 200 };
    },
    retryDelaysMs: [5, 10, 20],
    sleepImpl: async (delayMs) => delays.push(delayMs),
  });

  const result = await readiness.start();

  assert.equal(calls, 3);
  assert.deepEqual(delays, [5, 10]);
  assert.equal(result.status, "ready");
});

test("retries after a temporary network error", async () => {
  let calls = 0;
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    fetchImpl: async () => {
      calls += 1;
      if (calls === 1) throw new TypeError("Network unavailable");
      return { status: 200 };
    },
    sleepImpl: noDelay,
  });

  const result = await readiness.start();

  assert.equal(calls, 2);
  assert.equal(result.status, "ready");
});

test("times out a health request and records the backend as unavailable", async () => {
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    maxAttempts: 1,
    requestTimeoutMs: 5,
    fetchImpl: (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      }),
    sleepImpl: noDelay,
  });

  const result = await readiness.start();

  assert.equal(result.status, "unavailable");
  assert.match(result.error, /timed out/);
});

test("stops after the attempt limit and allows a manual retry", async () => {
  let calls = 0;
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    maxAttempts: 3,
    retryDelaysMs: [1, 2],
    fetchImpl: async () => {
      calls += 1;
      return { status: calls <= 3 ? 503 : 200 };
    },
    sleepImpl: noDelay,
  });

  const exhausted = await readiness.start();
  assert.equal(calls, 3);
  assert.equal(exhausted.status, "unavailable");

  const retried = await readiness.retry();
  assert.equal(calls, 4);
  assert.equal(retried.status, "ready");
});

test("shares one in-flight request across repeated start calls", async () => {
  let calls = 0;
  let resolveFetch;
  const readiness = createBackendReadiness({
    healthUrl: "https://api.example/health",
    fetchImpl: () => {
      calls += 1;
      return new Promise((resolve) => {
        resolveFetch = resolve;
      });
    },
    sleepImpl: noDelay,
  });

  const firstStart = readiness.start();
  const secondStart = readiness.start();

  assert.equal(firstStart, secondStart);
  assert.equal(calls, 1);
  resolveFetch({ status: 200 });
  assert.equal((await firstStart).status, "ready");
});
