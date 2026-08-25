# Interview Q&A (≥10)

Each answer references code/contracts, not just prose.

**1. Two retry domains — why?** Provider retry repeats the same logical attempt on transient `RATE_LIMIT/TIMEOUT/UNAVAILABLE` (2 per streak, full-jitter `U(0, min(8, 0.25·2^i))`, `Retry-After` only if it fits deadline). Validation repair creates a new logical attempt with corrective, bounded feedback. Separate counters (`provider_retries` vs `validation_retries`), metrics (`provider_retries_total` vs `repairs_total/attempts`), and logs — conflating them hides amplification. Tests: `test_resilience/*` vs `test_structured_generation_repair/*`.

**2. What is trusted output?** 200 `data` is canonical JSON from a validated Pydantic instance after parse → Pydantic → business. Not raw provider text. Guaranteed by the pipeline; `RECEIVED` before any token, and no `data` on `PERSISTENCE_ERROR`.

**3. Why two retry counters in the response?** `provider_retries = provider_calls − logical_attempts`; `validation_retries = logical_attempts − 1`. Tells whether cost was transport vs quality repair. Ex: `1/3` vs `3/1` diagnose very different failures (see `docs/operations/runbooks.md`).

**4. Pydantic schema vs provider projection?** Public JSON Schema = full app contract (discovery). Provider projection = subset the OpenAI structured-output mode actually supports (e.g., strip `anyOf` for optionals). Startup fails if projection is unsupported (A-03) — don't silently weaken the contract.

**5. A-01 — why mechanical validators, no source-grounding?** Free-text presence (“field absent from source”) can't be proven mechanically without an LLM. V1 forbids `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE` / `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE`; invented-but-schema-valid values are accepted and nudged via prompt (A-01/ADR-013).

**6. A-02 — fail-closed persistence, why?** Without `RECEIVED` you spend tokens you can't audit; without durable `SUCCEEDED` you return data you can't prove. Hence: write `RECEIVED` or 503 no call; after trusted result retry `complete_success` 3× or `PERSISTENCE_ERROR` 503 (encrypted 503 replays for idempotency, never trusted data).

**7. A-06 — per-process limits, why no Redis?** Simplicity for V1. `60/min` and concurrency `8` per key per process; 3 replicas ⇒ 3× cluster total. Documented at `docs/operations/multi-instance-limits.md`. Missing key hashing vs raw secret.

**8. A-11 — why doesn't `/health/ready` probe the LLM?** Readiness drives rollout/restart. Provider blips must not recycle instances. Ready pings DB + registry only; provider health is metrics.

**9. Idempotency threat model?** `IDEMPOTENCY_CONFLICT` 409 on changed body; coalescing around one `IN_PROGRESS` (single generation); AES-GCM 24h TTL with AAD = `client_id || request_hash`; new key needed after TTL.

**10. How are budgets enforced?** Total: 5 provider calls / 3 logical / 2 repairs / 2 provider retries streak / 60s (cap 120). Earliest exhausted wins. Worst-case `5×(p95+0.75s) ≤ 60s` (`docs/operations/resilience-evidence.md`).

**11. Repair observability & idempotency edge?** Capped feedback (20 issues, 8 KiB prior), no-progress SHA, `details: {code,path}` only. Persist-failed success becomes `FAILED` 503 so replay doesn't leak trusted data.

**12. Why goldens assert invariants, not exact JSON?** Live LLM phrasing is nondeterministic; brittle string equality fails. Goldens check `schema + business` invariants (`tests/golden/sources/*`, `tests/eval/test_golden_sources.py`) and fake payloads for determinism.
