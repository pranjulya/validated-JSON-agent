# Retry domains — why two counters

Output quality and transport reliability are different risks, so they get separate mechanisms, counters, metrics, and logs.

## Provider retry (transport)

- Trigger: `PROVIDER_RATE_LIMIT` / `PROVIDER_TIMEOUT` / `PROVIDER_UNAVAILABLE` — transient, retryable category.
- Behavior: repeat **the same logical attempt** (`Same ProviderRequest`) with full-jitter `uniform(0, min(8s, 0.25*2^index))`, at most 2 per streak. Respects integer-second `Retry-After` only when it still fits the 60s deadline.
- Counters/metrics: `provider_calls`, `provider_retries`; `structured_generation_provider_retries_total{provider,reason}`. `logical_attempts` stays 1.
- Stop even if retries remain when deadline or total-call budget (5) would be exceeded.

## Validation repair (output quality)

- Trigger: `JSON_PARSE_ERROR` / `SCHEMA_VALIDATION_ERROR` / repairable `BUSINESS_VALIDATION_ERROR`.
- Behavior: new **logical attempt** with a `PromptBuilder.repair` prompt carrying the authoritative schema + sanitized, bounded failure feedback (max 20 issues, 8 KiB prior output). At most 2 repairs / 3 logical attempts total. No-progress SHA (canonical prior JSON + sorted issue codes) stops early regardless of remaining budget.
- Counters/metrics: `logical_attempts`, `validation_retries`, `repaired`; `structured_generation_repairs_total{outcome}` and `structured_generation_attempts`. Provider retries stay separate.
- Failures that never repair: refusal/policy (`PROVIDER_REFUSAL`, `CONTENT_POLICY_ERROR`), unknown/disabled schema, client errors, infra errors, non-repairable business rules.

**Why not one counter?** Conflating them hides amplification (`5 × (p95+backoff) ≤ 60s` needs both budgets), misattributes cost, and would let `while invalid` exhaust tokens or mask provider health as a quality spike. Tests prove the split: `tests/unit/test_resilience.py::test_*` for provider jitter/deadline; `tests/unit/test_structured_generation_repair.py::*` for the 20/no-progress/budget limits.
