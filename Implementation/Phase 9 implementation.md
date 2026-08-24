# Phase 9 — Provider Resilience: Implementation Plan

> **Document role:** Executable Phase 9 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.
> **Status:** Implemented (2026-08-24).
> **Source of truth:** `Implementation.md` §22 Phase 9, §6.1 deadlines, §8.3 `RetryPolicy` vs wrapper split, §8.5 item 5, §12 provider / exhausted / deadline codes, §13.1–13.3 / §13.5, A-07, FR-013 / FR-014, §18.1 backoff with fake clock/randomness, §18.2 #6–7 and #9, §19 rate-limit / timeout / disconnect rows, §20 `infrastructure/providers/resilience.py`.
> **Depends on:** Phase 4 `RetryPolicy` / `RetryBudget` / `FailureClassifier` / `LLMProvider` / `ProviderError`; Phase 8 `StructuredGenerationService` (one logical attempt).
> **Authorship:** Grok. Locked decisions in §3 make this a **drop-in wrapper** around `LLMProvider`: full jitter, `Retry-After`, 60s deadline, cancellation, total call budget, **no** validation repair.

For agentic workers: work this phase only. Do not implement repair prompts, no-progress hash, POST `/v1/generations`, OpenAI SDK mapping, or real `time.sleep` in tests. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If Phase 8 `StructuredGenerationService` is missing, **stop**. Do not invent an orchestrator inside the wrapper.

---

## 1. Outcome and Measurable Success Criteria

**Build:** a transient **retry wrapper** (`ResilientLLMProvider`) that repeats the **same** logical generation attempt after rate limit / timeout / unavailability, with exponential **full jitter**, optional `Retry-After`, wall-clock deadline, cancellation checks, and the total provider-call budget.

**Learn:** retry safety, backoff, amplification. Provider retries are a different domain from validation repair (§13.1). They share the **call budget and deadline** but not the counter.

**Success criteria (all demonstrable):**

1. Fake-clock + fake-random tests prove: max **2 provider retries per transient streak** (3 inner calls) unless the **total remaining call budget** is smaller.
2. Non-retryable failures (`auth`, `bad_request`, `refusal`, `content_policy`, `unknown`) call the inner provider **once** and never sleep.
3. **Deadline beats remaining retry counts:** if `clock.now() >= deadline` before a call or before a sleep, stop. If a sleep would land on/after the deadline, do not sleep and do not call again.
4. Total inner calls across the wrapper invocation never exceed `budget.provider_calls_remaining` and never exceed the §13.2 default of **5** for a full budget.
5. Valid `Retry-After` (integer seconds) is honored **only** when it fits in the remaining deadline; otherwise do not wait that long — stop (deadline wins).
6. Cancellation: a token/flag checked before each inner call and before each sleep; after cancel, **zero** further inner calls. **No new `FailureCode`.**
7. Phase 8 happy path still: inner calls `1`, sleeps `0`, metadata `(1,1,0,0,False)` when the wrapper is injected.
8. Timeout-then-success (§18.2 #6): inner calls `2`, `provider_retries=1`, still **one** logical attempt, `repaired=false`.
9. Transient until streak/budget exhaustion (§18.2 #7): terminal `PROVIDER_RETRY_EXHAUSTED` with `cause_code` the last concrete provider code; HTTP mapping 504 if cause is timeout else 503 (Phase 4 D6) is catalog-side — the wrapper/orchestrator must **set** `cause_code`.
10. No validation-repair behavior: bad JSON is returned to the orchestrator as a success *payload* or parse failure — the wrapper does not re-call because output was invalid.
11. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`. Tests must not use wall-clock `time.sleep` for backoff.

---

## 2. In Scope / Out of Scope

**In scope**

- `infrastructure/providers/resilience.py` — `ResilientLLMProvider`.
- Injected `Sleeper` + `RandomSource` + `Clock` + optional `CancellationToken` (tiny Protocols; prefer extending `ports/time.py` rather than a new package).
- Optional additive field `retry_after_seconds: float | None` on `ProviderError` (not a new failure code).
- Wrapper outcome that reports **inner** `provider_calls` / `provider_retries` so Phase 8 metadata stays honest.
- Wiring: `StructuredGenerationService` receives an `LLMProvider`. In tests, pass the wrapper around `FakeLLMProvider`. Production `create_app` wiring of a real adapter can wait for Phase 11 if `create_app` still has no generate route — **do not** add the HTTP route here.
- Tests: fake clock, fake rng, fake sleeper that **advances the clock** by the requested delay.

**Out of scope**

- Validation repair, second logical attempt, repair prompts, A-10 hash → **Phase 10**.
- POST `/v1/generations` → **Phase 11**.
- OpenAI SDK, HTTPX timeouts as such → **Phase 6** (adapter). Wrapper consumes **normalized** `ProviderError` kinds only.
- PostgreSQL persist jitter → **Phase 12**.
- Real exporters → **Phase 14**.
- New taxonomy codes (`CANCELLED`, extra retry codes).
- Combining provider + validation counters into one integer.
- `while invalid:` loops.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | `ResilientLLMProvider` **implements the same** `LLMProvider` Protocol **or** a thin `generate(request, budget, cancel=...)` used only by the orchestrator. Prefer **not** changing Phase 4 `LLMProvider.generate(request)` if that would hide budget from the wrapper. **Lock:** add `ResilientProvider` in `ports/provider.py`: `generate(request: ProviderRequest, budget: RetryBudget, cancelled: Callable[[], bool] \| None = None) -> ResilientOutcome`. Orchestrator (Phase 8) is updated to call this when injected; tests that still pass a raw fake use a **passthrough** adapter with retries=0. | Wrapper must see budget; Phase 4 port stays the inner SDK shape. |
| D2 | `ResilientOutcome` frozen: `result: ProviderSuccess \| ProviderError`, `provider_calls: int`, `provider_retries: int`, `terminal_failure: Failure \| None`. On inner success, `terminal_failure is None`. On stop, `terminal_failure` is classified (`PROVIDER_*` or `PROVIDER_RETRY_EXHAUSTED` or `DEADLINE_EXCEEDED`). | Orchestrator must not guess call counts. |
| D3 | Inner `LLMProvider.generate(request)` is called with `request.deadline` unchanged (overall request deadline). Adapter-level connect/read timeouts remain Phase 6. | One deadline (A-07). |
| D4 | Retryable inner kinds **only:** `rate_limit`, `timeout`, `unavailable`. Not: `auth`, `bad_request`, `refusal`, `content_policy`, `unknown`. | §13.3. |
| D5 | Streak: first inner call is not a retry. Each subsequent inner call for the **same** wrapper invocation increments `provider_retries` and decrements `provider_retries_remaining`. Cap: **2 retries** (3 calls) per streak. | §13.2. |
| D6 | Every inner call (success or fail) decrements `provider_calls_remaining` via `budget.with_provider_call()`. If remaining is 0 **before** a call, do not call; if the last result was retryable, terminal `PROVIDER_RETRY_EXHAUSTED` with that cause; if no call was ever made because budget was 0 at entry, that is an orchestrator defect — test it as `INTERNAL_ERROR` or skip generate. Phase 8 always starts with 5. | FR-014. |
| D7 | `RetryPolicy.decide` is the **only** retry oracle. Wrapper does not `if kind == timeout: retry`. It classifies the inner error to a `Failure`, then `decide(failure, budget, now)`. | §25.3 never substring; policy stays pure. |
| D8 | **Full jitter** (AWS style): `delay = rng.uniform(0, min(CAP, BASE * 2**retry_index))` with `retry_index` starting at **0** for the first retry. **BASE = 0.25 s**, **CAP = 8.0 s**. Named constants. Not client-controlled. | §13.3; values were unspecified — lock so tests do not drift. 2 sleeps fit easily in 60s. |
| D9 | `Retry-After`: `ProviderError.retry_after_seconds` if present, finite, `>= 0`, and `now + that delay < deadline`, **replaces** jitter for that retry. HTTP-date `Retry-After` is **out of V1** (integer seconds only). Invalid / negative → ignore and use jitter. If `retry_after` does not fit the remaining deadline → **do not sleep**, stop with `DEADLINE_EXCEEDED` (deadline beats Retry-After). | §13.3 “honor a valid Retry-After that fits”. |
| D10 | Sleep goes through `Sleeper.sleep(seconds)`. Production sleeper may call `time.sleep`. **Tests never call real sleep.** `FakeSleeper` records delays and advances `FakeClock`. | §18.1. |
| D11 | `RandomSource.uniform(a, b) -> float`. Tests pin `0` (min delay) and `b` (max delay) separately so bounds are proven. | Determinism. |
| D12 | Deadline checks (all use `clock.now()`): (a) before inner call, (b) before computing sleep, (c) if `now + delay >= deadline`, skip sleep and stop `DEADLINE_EXCEEDED`. Do not start an inner call that cannot beat the deadline (now >= deadline). | A-07 / §18.2 #9. |
| D13 | Cancellation: `cancelled()` true → **no** further inner calls, **no** further sleeps. Raise or return a dedicated internal `RequestCancelled`. **Do not add a FailureCode.** Orchestrator: persist FAILED if RECEIVED exists; return `Failure`? Lock: map cancellation to **stop without a public generate envelope** in Phase 11. For Phase 9 unit tests of the wrapper, assert call/sleep counts only. If the orchestrator must return something in-process, use `DEADLINE_EXCEEDED` **only** for wall-clock; for cancel, let `RequestCancelled` propagate and add an orchestrator test that it does not retry. | §12 has no `CANCELLED`; Phase 4 D22. |
| D14 | On streak/budget exhaustion after retryable errors: `Failure.code = PROVIDER_RETRY_EXHAUSTED`, `cause_code =` last concrete (`PROVIDER_TIMEOUT` / `RATE_LIMIT` / `UNAVAILABLE`). Envelope retryable **false**. | §12 note on exhausted vs root cause. |
| D15 | Wrapper does **not** parse JSON, does **not** look at payload validity, does **not** call `PromptBuilder`. Same `ProviderRequest` on every inner retry (same messages, same schema). | Provider domain ≠ repair domain. |
| D16 | Orchestrator metadata: `provider_calls` = inner calls; `provider_retries` = inner retries; `logical_attempts` still 1; `validation_retries` 0; `repaired` false. | §14.2. |
| D17 | Persist: each **inner** provider call is `record_attempt` with `attempt_kind=PROVIDER_RETRY` for retries and `INITIAL` for the first call of the logical attempt. If that is too much persistence coupling, lock the **minimum**: one attempt row per inner call with kind set. Prefer this — §15.2 has `PROVIDER_RETRY`. | Audit completeness. |
| D18 | No `except Exception: retry` inside the wrapper. Inner unexpected exceptions: classify `INTERNAL_ERROR`, do not retry. | §25.3. |
| D19 | Do not import OpenAI, HTTPX, FastAPI, SQLAlchemy in `resilience.py`. | Infrastructure but still SDK-free. |
| D20 | Production default deadline 60s already set in Phase 8. Wrapper only **enforces** it. Configurable upper bound 120s remains settings, not a wrapper constant. | A-07. |
| D21 | Worst-case amplification for **this** phase (one logical attempt): up to **3** inner calls (1 + 2 retries) plus up to 2 sleeps ≤ 8s each. Document in the learning table that **request-wide** worst case is still **5** calls once Phase 10 exists. Do not raise the 5-call cap. | §13.5. |
| D22 | Keep Phase 4 `RetryPolicy` **pure** (no sleep). Wrapper **executes** `decide` + sleep. Do not move sleep into `domain/policies.py`. | §8.3. |

**Close-out ruling on D17:** the binding `Implementation.md` phase order keeps persistence,
including RECEIVED-before-spend and per-provider-call attempt rows, in **Phase 12**. Phase 9
therefore reports honest in-memory provider call/retry metadata but does not inject a repository or
persist attempt rows. The older Task 8/D17 wording does not pull Phase 12 work into this phase.

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/infrastructure/__init__.py` | Package marker. No SQLAlchemy import. |
| `src/structured_output_gateway/infrastructure/providers/__init__.py` | Marker. |
| `src/structured_output_gateway/infrastructure/providers/resilience.py` | `ResilientLLMProvider`, backoff constants, `ResilientOutcome`. |
| `src/structured_output_gateway/ports/sleep.py` **or** extras on `ports/time.py` | `Sleeper`, `RandomSource`, `CancellationToken` (callable or Protocol). Prefer **`ports/time.py`** to avoid a one-liner module. |

### 4.2 Modified

| File | Change |
|---|---|
| `ports/provider.py` | `ProviderError.retry_after_seconds: float \| None = None`. `ResilientOutcome` + `ResilientProvider` Protocol if not colocated with the wrapper type. |
| `application/structured_generation.py` | Call `ResilientProvider` (or accept either inner provider via a tiny passthrough). Copy inner call/retry counts into `GenerationMetadata`. Record one attempt per inner call. **Still no repair loop.** |
| `domain/failures.py` | No new codes. Ensure exhausted + `cause_code` factory used by the wrapper/orchestrator. |
| `tests/unit/test_domain_imports.py` | `infrastructure/providers/resilience.py` may exist; still forbid `openai` / `fastapi` / `sqlalchemy` / `opentelemetry`. |
| `AGENTS.md` | When implementing: Phase 9 complete; next Phase 10. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_resilience.py` | Fake clock/rng/sleeper matrix §5. |
| `tests/unit/test_structured_generation.py` | Add timeout-then-success and exhaustion rows; keep Phase 8 success green. |
| `tests/fakes/sleeper.py` | Records delays; advances clock; checks cancel. |
| `tests/fakes/random.py` | Scriptable `uniform`. |

### 4.4 Do not create

`primary_provider.py` (Phase 6 if missing — **stop**, do not write an SDK adapter here), `api/routes/generations.py`, repair modules, Alembic.

---

## 5. Scenario Matrix

Use `t0` frozen, `deadline = t0 + 60s`, full `RetryBudget` defaults unless noted. `rng.uniform` pinned per row.

### 5.1 Non-retryable — one call, zero sleeps

| Inner sequence | Calls | Sleeps | Terminal |
|---|---:|---:|---|
| `auth` | 1 | 0 | `PROVIDER_AUTH_ERROR` |
| `bad_request` | 1 | 0 | `PROVIDER_BAD_REQUEST` |
| `refusal` | 1 | 0 | `PROVIDER_REFUSAL` |
| `content_policy` | 1 | 0 | `CONTENT_POLICY_ERROR` |
| `unknown` | 1 | 0 | `INTERNAL_ERROR` **or** catalog mapping already locked in Phase 4 — **do not retry either way** |
| success | 1 | 0 | `ProviderSuccess` |

Anti-substring: inner error kind `auth` with message `"timeout"` → `PROVIDER_AUTH_ERROR`, 1 call.

### 5.2 Retryable then success (§18.2 #6)

| Inner sequence | rng | Calls | Retries | Sleeps | Sleep bound | Result |
|---|---|---:|---:|---:|---|---|
| timeout, success | uniform → 0 | 2 | 1 | 1 | `0 <= d <= 0.25` | success |
| rate_limit, success | uniform → max | 2 | 1 | 1 | `d == 0.25` (first retry index 0) | success |
| unavailable, unavailable, success | 0 | 3 | 2 | 2 | second sleep cap `<= 0.50` | success |

Metadata after orchestrator: `logical_attempts=1`, `provider_calls` as above, `provider_retries` as above, `validation_retries=0`, `repaired=false`.

### 5.3 Exhaustion (§18.2 #7)

| Setup | Calls | Terminal | cause_code |
|---|---:|---|---|
| timeout × 3 (streak 2 retries) | 3 | `PROVIDER_RETRY_EXHAUSTED` | `PROVIDER_TIMEOUT` |
| rate_limit × 3 | 3 | `PROVIDER_RETRY_EXHAUSTED` | `PROVIDER_RATE_LIMIT` |
| `provider_calls_remaining=1`, then timeout | 1 | `PROVIDER_RETRY_EXHAUSTED` | `PROVIDER_TIMEOUT` |
| `provider_retries_remaining=0` at entry (should not happen on first call) | 1 | first error stands if first call is the only allowed; **no retry** | concrete code |

### 5.4 Deadline beats retries (§18.2 #9)

| Setup | Calls | Sleeps | Terminal |
|---|---:|---:|---|
| `now >= deadline` before first call | 0 | 0 | `DEADLINE_EXCEEDED` |
| timeout at `deadline - 0.01s`; jitter would be 0.25s | 1 | 0 | `DEADLINE_EXCEEDED` (sleep skipped) |
| `Retry-After=120` with 60s remaining | 1 | 0 | `DEADLINE_EXCEEDED` |
| `Retry-After=1` with 60s remaining, then success | 2 | 1 (exactly 1.0s on fake clock) | success |

### 5.5 Retry-After vs jitter

| `retry_after_seconds` | Remaining | Sleep |
|---|---|---|
| `2.0` | 60s | **2.0**, not jitter |
| `None` | 60s | jitter |
| `-1` | 60s | jitter (invalid ignored) |
| `100` | 60s | **no sleep**, deadline stop |

### 5.6 Cancellation

| Setup | Calls after cancel | Sleeps after cancel |
|---|---:|---:|
| cancel before first call | 0 | 0 |
| timeout, then cancel before sleep | 1 | 0 |
| timeout, sleep starts, cancel flag during sleeper | sleeper returns immediately; no 2nd call | 1 attempt recorded, aborted |

No new failure code assertions required; assert no third call.

### 5.7 Wrapper does not steal Phase 10

| Inner | Calls |
|---|---:|
| `ProviderSuccess` with **invalid** JSON / schema-invalid object | **1** (orchestrator classifies; no wrapper retry) |

### 5.8 Phase 8 regression

All three schemas first-attempt success through wrapper+fake: still `(1,1,0,0,False)`, zero sleeper records.

### 5.9 HTTP regression

POST `/v1/generations` still **404**.

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
BASE_DELAY_SECONDS = 0.25
CAP_DELAY_SECONDS = 8.0
MAX_PROVIDER_RETRIES_PER_STREAK = 2  # already on RetryBudget default

@dataclass(frozen=True, slots=True)
class ResilientOutcome:
    result: ProviderSuccess | ProviderError
    provider_calls: int
    provider_retries: int
    terminal_failure: Failure | None = None


def full_jitter(retry_index: int, rng: RandomSource) -> float:
    high = min(CAP_DELAY_SECONDS, BASE_DELAY_SECONDS * (2 ** retry_index))
    return rng.uniform(0.0, high)
```

Wrapper loop (conceptual):

```text
calls = 0
retries = 0
last_failure = None
loop:
    if cancelled(): raise RequestCancelled
    if now >= deadline: return exhausted/deadline (0 extra calls)
    if budget.provider_calls_remaining == 0: return PROVIDER_RETRY_EXHAUSTED(cause)
    inner = llm.generate(request)
    calls += 1
    budget = budget.with_provider_call()
    if inner is ProviderSuccess: return ResilientOutcome(inner, calls, retries)
    failure = classify(inner)
    last_failure = failure
    action = policy.decide(failure, budget, now)
    if action != provider_retry: return ResilientOutcome(inner, calls, retries, failure)
    # would retry
    if retries >= 2: return exhausted(cause=failure.code)
    delay = retry_after if fits else full_jitter(retries)
    if now + delay >= deadline or cancelled(): return deadline/cancel
    sleeper.sleep(delay)
    retries += 1
    budget = budget.with_provider_retry()  # decrements provider_retries_remaining
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task.

### Task 1: Pre-flight

- [ ] Phase 8 tests green.
- [ ] Restate: no repair, no generate HTTP, no SDK, no real sleep in tests.

### Task 2: Ports extras

- [ ] `retry_after_seconds` on `ProviderError`.
- [ ] `Sleeper`, `RandomSource`, cancel callable on `ports/time.py`.
- [ ] `ResilientOutcome` type.
- [ ] Commit.

### Task 3: Non-retryable + success (wrapper unit)

- [ ] Failing tests §5.1.
- [ ] Wrapper with loop that does not yet retry.
- [ ] Green. Commit.

### Task 4: Full jitter retry-then-success

- [ ] Fake clock/rng/sleeper. Tests §5.2.
- [ ] `decide` + sleep + second call.
- [ ] Green. Commit.

### Task 5: Exhaustion + cause_code

- [ ] Tests §5.3.
- [ ] Green. Commit.

### Task 6: Deadline and Retry-After

- [ ] Tests §5.4–5.5. Deadline wins over remaining retry counts and over Retry-After that does not fit.
- [ ] Green. Commit.

### Task 7: Cancellation

- [ ] Tests §5.6.
- [ ] Green. Commit.

### Task 8: Orchestrator wiring

- [ ] Timeout-then-success metadata. Invalid JSON does not extra-call (§5.7–5.8).
- [ ] Attempt rows: INITIAL then PROVIDER_RETRY.
- [ ] Persist-before-spend still holds (RECEIVED before first inner call).
- [ ] Green. Commit.

### Task 9: Gates + close-out

- [x] `ruff` / `mypy` / `pytest`
- [x] Grep tests for `time.sleep` / `asyncio.sleep` in unit tests — **none** for backoff.
- [x] No POST generate route. No repair module.
- [x] Fill learning table.
- [x] `AGENTS.md`: Phase 9 complete; next Phase 10 Validation Repair.

---

## 8. Verification Checklist

- [x] Retryable kinds retry; non-retryable kinds call once.
- [x] Streak cap 2 retries; total calls honor remaining budget (max 5 on a full budget).
- [x] Full jitter bounds proven with fake rng at 0 and at high.
- [x] BASE=0.25, CAP=8 named constants; no magic numbers in tests except those.
- [x] Deadline skip: 0 extra calls, 0 disallowed sleeps.
- [x] Retry-After honored iff it fits; integer seconds only.
- [x] Cancel: no further calls.
- [x] Exhausted carries `cause_code`; not a generic `INTERNAL_ERROR`.
- [x] Auth error whose message is `"timeout"` is not retried.
- [x] Invalid provider JSON does not cause a wrapper retry.
- [x] Phase 8 three-schema success still `(1,1,0,0,False)`.
- [x] Wrapper file has no OpenAI/FastAPI/SQLAlchemy import.
- [x] POST `/v1/generations` 404.
- [x] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why is provider retry a different counter from validation repair? | A provider retry repeats the same logical attempt after a normalized transient transport/provider failure; validation repair changes the prompt after a parse, schema, or business failure and starts another logical attempt. Separate counters preserve that distinction while both consume the same request-wide call budget and deadline. |
| Why full jitter instead of exponential without jitter? | Exponential delay alone makes concurrent clients retry in synchronized waves. Full jitter samples anywhere from zero to the exponential cap, spreading retries and reducing renewed load spikes while retaining bounded backoff. |
| Why does deadline beat a remaining retry count? | Retry counters grant permission, not extra wall-clock time. Once the request deadline is reached—or a proposed delay would land on or after it—another sleep/call cannot meet the request contract and would only amplify work after the useful window. |
| Why is `RetryPolicy.decide` still not allowed to sleep? | The policy is a deterministic domain decision over failure, budget, and time. Keeping the side effect in the infrastructure wrapper makes policy tests pure and lets tests inject a fake sleeper/clock without putting wall-clock behavior in the domain layer. |
| Simpler alternative rejected (`for _ in range(5): try: call`)? | It conflates the request-wide call cap with the two-retry transient-streak cap, can retry non-retryable or invalid-output failures, and omits deadline, Retry-After, cancellation, cause-code, jitter, and honest accounting rules. |
| What is the documented worst-case amplification once Phase 10 exists? (5 calls, 3 logical attempts, 60s) | At most **5 provider calls** across at most **3 logical attempts** within the single **60-second** request deadline. A Phase 9 transient streak remains capped at 2 retries (3 calls), and Phase 10 must share—not reset—the request-wide five-call budget. |

---

## 10. Risks / Watch-outs

- **Phase 10 theft.** Re-calling because JSON/schema/business failed is not resilience.
- **Double retry.** Orchestrator must not retry transients *and* the wrapper retry them.
- **Real sleep in CI.** Instant fail the review if unit tests block on `time.sleep(0.25)`.
- **Substring classification.** Wrapper uses kinds + `FailureClassifier`, never `"timeout" in str(exc)`.
- **Retry-After bombs.** A 3600s Retry-After must not hold the request; deadline wins.
- **Budget desync.** Metadata `provider_calls` must equal inner calls, including failed ones.
- **New failure codes.** Do not add `CANCELLED` to make tests prettier.
- **Moving sleep into domain/policies.py.** Forbidden by §8.3.

---

## 11. Explicitly Not Done When Phase 9 Ends

Not done because a timeout was retried once in a notebook.

Not done if:

- invalid JSON caused a second inner call;
- unit tests real-sleep;
- POST `/v1/generations` works;
- repair prompts exist;
- `PROVIDER_RETRY_EXHAUSTED` lacks `cause_code`;
- deadline is ignored when retries remain;
- `RetryPolicy.decide` sleeps.

Stop at the phase boundary and request review. Next: **Phase 10 — Validation Repair**.
