const DEFAULT_RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 10000];

export function createBackendReadiness({
  healthUrl,
  fetchImpl = globalThis.fetch,
  maxAttempts = 6,
  requestTimeoutMs = 10000,
  retryDelaysMs = DEFAULT_RETRY_DELAYS_MS,
  sleepImpl = (delayMs) =>
    new Promise((resolve) => setTimeout(resolve, delayMs)),
}) {
  let snapshot = {
    status: "idle",
    attempt: 0,
    maxAttempts,
    error: null,
  };
  let activePromise = null;
  const listeners = new Set();

  function publish(nextSnapshot) {
    snapshot = nextSnapshot;
    listeners.forEach((listener) => listener());
  }

  async function checkHealth(attempt) {
    publish({ status: "checking", attempt, maxAttempts, error: null });
    const controller = new AbortController();
    const timeoutId = setTimeout(
      () => controller.abort(),
      requestTimeoutMs,
    );

    try {
      const response = await fetchImpl(healthUrl, {
        method: "GET",
        signal: controller.signal,
      });

      if (response.status === 200) {
        publish({ status: "ready", attempt, maxAttempts, error: null });
        return true;
      }

      return `Health check returned HTTP ${response.status}.`;
    } catch (error) {
      return controller.signal.aborted
        ? `Health check timed out after ${requestTimeoutMs} ms.`
        : error instanceof Error
          ? error.message
          : "Network error while checking backend readiness.";
    } finally {
      clearTimeout(timeoutId);
    }
  }

  async function runAttempts() {
    let lastError = "Backend is not ready.";

    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      const result = await checkHealth(attempt);
      if (result === true) return snapshot;

      lastError = result;
      if (attempt < maxAttempts) {
        publish({ status: "retrying", attempt, maxAttempts, error: lastError });
        const delayIndex = Math.min(attempt - 1, retryDelaysMs.length - 1);
        await sleepImpl(retryDelaysMs[delayIndex] ?? 0);
      }
    }

    publish({
      status: "unavailable",
      attempt: maxAttempts,
      maxAttempts,
      error: lastError,
    });
    return snapshot;
  }

  function run() {
    if (activePromise) return activePromise;

    activePromise = runAttempts().finally(() => {
      activePromise = null;
    });
    return activePromise;
  }

  function start() {
    if (snapshot.status === "ready" || snapshot.status === "unavailable") {
      return Promise.resolve(snapshot);
    }
    return run();
  }

  function retry() {
    if (snapshot.status === "ready") return Promise.resolve(snapshot);
    if (activePromise) return activePromise;
    return run();
  }

  function subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  return {
    getSnapshot: () => snapshot,
    retry,
    start,
    subscribe,
  };
}
