# Operations runbooks (V1)

Operational, not marketing. Metrics names are from Implementation.md §16.2.

## 1. Provider outage

**Detect.** `structured_generation_provider_calls_total{outcome="error"}` spike;
`structured_generation_failures_total{failure_code="PROVIDER_UNAVAILABLE|PROVIDER_TIMEOUT|PROVIDER_RETRY_EXHAUSTED"}`.

**Impact.** Generate returns 503/504. No unvalidated JSON. Clients should retry with backoff.

**Action.** Confirm provider status and `GATEWAY_PROVIDER_BASE_URL`. Do not raise V1 call/repair budgets. Drain in-flight requests; `/health/live` stays 200.

**Do not.** Add a second provider fallback. Probe the LLM from readiness (A-11).

## 2. Persist fail-closed

**Detect.** `structured_generation_failures_total{failure_code="PERSISTENCE_ERROR"}` > 0.
Postgres errors in application logs (no raw input).

**Impact.** HTTP 503. Trusted payloads are **not** returned if the success write cannot complete. `RECEIVED` is recorded before any provider call; if that write fails, the provider is not called.

**Action.** Check `GATEWAY_DATABASE_URL`, pool exhaustion, disk, failovers. Run migrations from the migrate job, not from API workers.

**Do not.** Return `data` because validation already succeeded. That violates A-02.

## 3. Validation-quality spike

**Detect.** `structured_generation_validation_failures_total` by `schema,version,layer,issue_code`;
`structured_generation_failures_total{failure_code="VALIDATION_RETRY_EXHAUSTED"}`;
first-attempt success ratio drop (see `docs/operations/alerts.md`).

**Impact.** More 422s and repair spend (still capped: 2 repairs, 3 logical attempts).

**Action.** Inspect goldens and issue codes. Fix prompts or a mechanical validator. Invented-but-schema-valid fields are V1-accepted (A-01) — do not add grounding codes.

**Do not.** Raise repair/call/deadline limits because goldens failed.

## 4. Rate-limit / retry storm

**Detect.** Gateway 429: `RATE_LIMITED_BY_GATEWAY` (60/min and concurrency 8 per process).
Provider 429: `structured_generation_provider_retries_total`.

**Impact.** Clients see 429 or 503 after provider retry exhaustion (2 retries/streak, 5 calls max).

**Action.** Confirm per-process limits (A-06). Scale processes, not a V1 Redis quota. Honor `Retry-After` only when it fits the remaining 60s deadline.

**Do not.** Disable jitter or turn `while invalid` into unbounded repair.

## 5. Poison idempotency key

**Detect.** `IDEMPOTENCY_CONFLICT` (409) for the same key and a different request hash; repeated 503 replays if the stored body is a persist failure.

**Impact.** Client cannot reuse that key for a different body for 24h TTL.

**Action.** Client must mint a new `Idempotency-Key`. Operators may wait for TTL; do not decrypt payloads for “just this once.”

**Do not.** Return a previously trusted body after a persist failure (encrypted FAILED 503 is the replay). Do not rotate the AES-GCM key in V1 (A-09).
