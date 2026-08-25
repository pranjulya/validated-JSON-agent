# Learning path — in your own words

Work the 15 topics from Implementation.md §21 as you would explain them to a reviewer. One or two sentences each; the tests are the proof.

1. **Structured output fundamentals** — LLMs return text; contracts need a schema. We constrain the model, then validate anyway.
2. **JSON & JSON Schema** — one JSON object per call; `additionalProperties: false`; provider-safe subset enforced at startup.
3. **Pydantic v2** — strict (`extra=forbid`, Decimal strings stay strings), `Email320` (320 not 254), field validators run first.
4. **Schema evolution** — version is `"1"`-style string; immutable `V1` model; `latest_version` = highest numeric among non-disabled; `active/deprecated/disabled` lifecycle.
5. **Parsing vs schema validation** — valid JSON can still be missing fields or wrong shapes. Parser says “is this JSON?”; Pydantic says “does it match the contract?”
6. **Business validation** — deterministic cross-field checks (invoice totals, security priority) after Pydantic; four issue codes, capped at 20, pure functions.
7. **Provider-native structured outputs** — we pass a provider-safe schema; the provider constrains generation, but final trust is Pydantic + business.
8. **Ports & adapters** — `LLMProvider`, `GenerationRepository`, `Telemetry`, fake `Clock`/`Sleeper`/`RNG` let the orchestrator be unit-tested without SDK/DB.
9. **Failure taxonomy** — 24 stable codes (§12) with layer, HTTP, and retry disposition; public `details: {code, path}` only, no stack traces or source text.
10. **Resilience** — 5 total calls / 3 logical attempts / 2 retries per streak; per-attempt backoff cap 8s, BASE 0.25s. Amplification `5×(p95+backoff)` must fit 60s; jitter is uniform, `Retry-After` only if it still fits the deadline.
11. **Repair prompting** — reason-aware repair (parse/schema/business), no-progress SHA of canonical JSON + issue codes, 8 KiB prior-output cap, 20-issue cap; invention of schema-valid values is V1-accepted (A-01).
12. **Persistence & privacy** — HMAC-SHA256 `input_fingerprint`, not raw input; `RECEIVED` before any token spend; success persisted with 3 retries or `PERSISTENCE_ERROR` 503 (no payload returned); raw content never durably stored.
13. **Observability** — JSON logs (denylist), Prometheus names §16.2 (no request-ID labels), OTel spans §16.3 (exporter down never fails a request), ok/fail split on dashboards.
14. **Testing nondeterminism** — fakes at provider/time/persist boundaries; contract, resilience, pipeline, golden, and opt-in `pytest -m provider` smoke (cap 3).
15. **Production operations** — `/health/ready` pings DB only (never LLM, A-11); per-process 60/min & 8 concurrent (A-06, no Redis); alerts on validation spike vs provider health separately; idempotency AES-GCM 24h TTL.

For each, answer: Why this exists · Contract enforced · What can fail · Why this boundary · Test that proves it · Signal that reveals it. Keep exercises small (e.g., hand-compute a retry budget, craft an invoice that fails `INVOICE_TOTAL_MISMATCH`).
