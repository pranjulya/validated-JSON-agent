# Resilience evidence (Phase 17)

Budgets are unchanged: **5** provider calls, **3** logical attempts, **2** provider retries per transient streak, **2** validation repairs, **60s** deadline (cap 120s). Phase 9 jitter: `uniform(0, min(8.0, 0.25 * 2**retry_index))` seconds.

This file cites tests. It does not fork the orchestrator.

## Amplification math (§13.5)

Worst-case amplification is `5 × (provider p95 + backoff)` and must fit in 60s.

Phase 9 backoff: retry index 0 cap **0.25s**, index 1 cap **0.50s**. A transient streak uses at most two sleeps, so extra wait ≤ **0.75s** (ignoring `Retry-After`).

Worked example with a **10s** provider p95:

```text
5 × (10s + 0.75s) = 53.75s  ≤  60s
```

If operator p95 is **8s** and backoff is wrongly treated as the **8s cap** on every call, `5 × (8+8) = 80s` does **not** fit. Do not raise the deadline. ADR if production p95 makes the 5-call worst case miss 60s.

`Retry-After` integer seconds replace jitter only when the sleep still finishes before the remaining deadline (`tests/unit/test_resilience.py::test_retry_after_honored_when_fits`, `test_retry_after_ignored_when_does_not_fit_deadline`).

## Existing bound tests (cite, do not duplicate)

| Fault | Evidence |
|---|---|
| Non-retryable provider (auth/bad request/refusal) calls once | `tests/unit/test_resilience.py::test_non_retryable_calls_once` |
| Retryable then success | `tests/unit/test_resilience.py::test_retryable_then_success` |
| Exhaustion carries cause | `tests/unit/test_resilience.py::test_exhaustion_carries_cause` |
| Deadline beats remaining retries | `tests/unit/test_resilience.py::test_deadline_beats_retry` |
| Jitter BASE 0.25 / CAP 8 | `tests/unit/test_resilience.py::test_jitter_bounds` |
| Cancel before first inner call | `tests/unit/test_resilience.py::test_cancel_before_first_call` |
| Budget defaults 2/2/5/3 | `tests/unit/test_retry_policy.py::test_retry_budget_defaults_match_plan` |
| No-progress stops without a third logical call | `tests/unit/test_structured_generation_repair.py::test_no_progress_stops_without_third_call` |
| Refusal is not repaired | `tests/unit/test_structured_generation_repair.py::test_must_not_repair_refusal` |
| Phase 8 single-call happy path | `tests/unit/test_orchestrator.py::test_single_call_guarantee_and_budget_allocated` |

## Phase 17 injections (fakes)

| Fault | Test |
|---|---|
| DB down before provider (`RECEIVED`) | `tests/eval/test_faults.py::test_db_down_on_received_is_fail_closed` |
| DB down after trusted result (no payload leak) | `tests/eval/test_faults.py::test_db_down_after_trusted_result_does_not_return_payload` |
| Timeout / connection-style unavailable | `tests/eval/test_faults.py::test_timeout_then_unavailable_map_to_provider_failures` |
| Provider 429 | `tests/eval/test_faults.py::test_rate_limit_429_maps_without_payload` |
| Exporter down must not fail generate | `tests/eval/test_faults.py::test_exporter_down_does_not_fail_generate` |

## Load method (fake only)

Tool: in-process FastAPI `TestClient`, no Locust.

1. First-attempt success: 200 posts, fake returns a recorded valid payload, gateway rate limit raised for the test only.
2. Worst-case: 20 posts, fake always `timeout`, injected sleeper/clock/RNG so wall time is not the backoff.

Mark: `pytest.mark.slow`. Run with `RUN_SLOW=1 pytest -m slow tests/eval/test_load_fake.py`.

**Numbers from this workspace (fake provider, no LLM sleep):** recorded when the slow tests run. Treat as method proof, not a 99.9% SLA.

| Scenario | n | p95 gateway overhead (excludes fake sleep) |
|---|---:|---|
| First-attempt success | 200 | p95 < 1.0s (asserted); both slow tests 1.53s wall on this laptop |
| Worst-case timeout exhaust | 20 | inner calls ≤ 5 per request (`test_worst_case_timeout_amplification_stays_inside_budget`) |

## Live smoke

Opt-in only: `RUN_PROVIDER_SMOKE=1 pytest -m provider`. Hard cap **3** live calls. Default pytest skips the marker.
