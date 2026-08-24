# Phase 8 — Orchestrator Happy Path: Implementation Plan

> **Document role:** Executable Phase 8 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phases 4–7 are complete** (Grok, 2026-08-24).  
> **Source of truth:** `Implementation.md` §22 Phase 8, §7.3–7.4 data flow / sequence, §8.3–8.6 orchestrator + state model, §10.3 validation chain, §12 taxonomy, §13.1–13.2 budgets (initialize only), §14.2 success metadata shape (domain, not HTTP), §15.5 / FR-025 / A-02 persist-before-spend, §18.2 orchestrator fakes (success + reject + persist-fail rows only), §19 first-attempt / unknown-schema / DB-before-spend rows, §20 `application/structured_generation.py`, A-01 / A-07.  
> **Depends on:** Phase 3 registry; Phase 4 ports + `Failure` + `FailureClassifier` + `RetryPolicy` + `RetryBudget` + `GenerationCommand`; Phase 5 `PromptBuilder.initial`; Phase 6 `LLMProvider` contract (tests use a fake — no SDK); Phase 7 parse → Pydantic → business pipeline.  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **one logical attempt, one provider call on the success path, classify-then-stop on failure**. Provider sleep/jitter is Phase 9. Repair prompts are Phase 10. POST `/v1/generations` is Phase 11.

For agentic workers: work this phase only. Do not implement `infrastructure/providers/resilience.py`, repair loops, no-progress hashing, HTTP generate, SQLAlchemy, or OpenTelemetry exporters. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If Phase 4–7 modules are missing (`domain/failures.py`, `domain/policies.py`, `ports/`, prompt builder, validation pipeline), **stop**. Do not stub those phases inside the orchestrator. This file is a plan, not permission to skip the sequence.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `StructuredGenerationService` — the application use-case coordinator for **one logical generation attempt** that either returns a trusted `GenerationResult` or a classified `Failure`.

**Learn:** application orchestration versus domain/infrastructure logic. The service sequences ports. It does not contain SDK translation, schema-specific rules, SQL, FastAPI types, or retry sleep.

**Success criteria (all demonstrable):**

1. All three V1 schemas succeed through **fakes**: `logical_attempts=1`, `provider_calls=1`, `validation_retries=0`, `provider_retries=0`, `repaired=false`. Returned `data` is canonical serialization of the validated Pydantic instance, never the provider payload object identity.
2. Unknown and disabled schema keys fail **before** `PromptBuilder.initial` and **before** `LLMProvider.generate` (FR-003 / FR-004). Fake provider call count is `0`.
3. `record_request` (`RECEIVED`) happens before the provider call. If that write fails, the provider is never called and the outcome is `PERSISTENCE_ERROR` (A-02 / FR-025).
4. After a trusted model, `complete_success` is called. If it fails, retry **up to 3 times total attempts** (initial + 2 more, matching “up to three bounded retries”), then `PERSISTENCE_ERROR`. **Do not return the trusted payload.** Persist retries do not increment provider or validation counters.
5. On first-attempt provider or validation failure, classify with `FailureClassifier`, ask `RetryPolicy.decide`, **do not execute** `provider_retry` or `validation_repair`. Persist terminal failure. Counters: `provider_calls=1` if the provider was reached, else `0`.
6. No schema-name `if/elif` in the orchestrator. Registry `SchemaDefinition` supplies model, provider schema, validator, token limit.
7. Domain + application + ports still do not import FastAPI, SQLAlchemy, OpenTelemetry, or OpenAI.
8. POST `/v1/generations` remains **404**. No `api/routes/generations.py`.
9. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- `application/structured_generation.py` — `StructuredGenerationService`.
- `application/results.py` (or colocated) — `GenerationResult`, `GenerationMetadata`, `GenerationOutcome` union.
- Constructor injection of: registry, `PromptBuilder`, `LLMProvider`, validation pipeline, `GenerationRepository`, `Clock`, `IdFactory`, `Telemetry`.
- Initialize `RetryBudget` with §13.2 defaults and `deadline = clock.now() + 60s` (A-07). Configurable upper bound 120s is a **settings field default**, not a client field.
- `RECEIVED` → success or first-attempt terminal failure (including `REJECTED` for unknown/disabled).
- Fake implementations under `tests/fakes/` only.
- Orchestrator tests covering §5 scenarios below (the **happy / reject / persist-fail** slice of §18.2).

**Out of scope**

- Transient retry wrapper, full jitter, `Sleeper`, `Retry-After`, cancellation token → **Phase 9**.
- Repair prompts, second logical attempt, no-progress hash, 8 KiB prior-output cap → **Phase 10**.
- POST `/v1/generations`, OpenAPI success body, rate limits, payload limits → **Phase 11**.
- PostgreSQL / Alembic / real `complete_success` jitter → **Phase 12**.
- Idempotency / AES-GCM → **Phase 13**.
- Prometheus / OTel exporters → **Phase 14**. Call `Telemetry.emit` with content-free fields; no-op fake is enough.
- Real OpenAI adapter work → **Phase 6** (already required as a *port*; do not add an SDK here).
- Changing retry limits, schema semantics, privacy, or public HTTP contracts (ADR required).

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | `StructuredGenerationService.generate(command: GenerationCommand) -> GenerationOutcome` is a **pure application method** (sync, matching Phase 4 `LLMProvider`). No FastAPI `Request`. | §8.1 / Phase 4 D12. |
| D2 | `GenerationOutcome` is `GenerationResult \| Failure`. Never a raw dict, never a provider SDK object. | FR-015. |
| D3 | `GenerationResult` is frozen: `request_id`, `schema_name`, `schema_version`, `data` (canonical JSON-ready mapping from `CanonicalModel.canonical_json()` / `model_dump(mode="json")`), `metadata: GenerationMetadata`. | §8.2 / §14.2 body without HTTP. |
| D4 | `GenerationMetadata` frozen: `logical_attempts: int`, `provider_calls: int`, `validation_retries: int`, `provider_retries: int`, `repaired: bool`. Happy path is `(1, 1, 0, 0, False)`. | §14.2 metadata. |
| D5 | Execution order is exactly §8.5 items 1–10 **except** items 5 and 8 **do not loop**: (1) resolve schema, (2) init budget+deadline, (3) `record_request` RECEIVED, (4) `PromptBuilder.initial`, (5) **one** `LLMProvider.generate`, (6) pipeline, (7) classify on failure, (8) `RetryPolicy.decide` for the **record** / tests, then **always stop** if not success, (9) `record_attempt`, (10) `complete_success` or `complete_failure`. | Phase boundary vs 9/10. |
| D6 | Provider request uses **provider-safe** `definition.provider_schema`, `temperature=0`, `max_output_tokens` from the definition, `model_alias` from the command, `deadline` from the budget. Messages from `PromptBuilder.initial` only. | A-03 / A-04 / FR-006. |
| D7 | Validation is **only** the Phase 7 pipeline. Orchestrator does not call Pydantic or business validators directly. | §10.3 layering. |
| D8 | Classify **before** any retry thought. Never `except Exception: retry`. Unknown `BaseException` → `INTERNAL_ERROR` with **no** `str(exc)` on `Failure.public_message`. | §12 / §25.3. |
| D9 | If `decide` returns `provider_retry` or `validation_repair`, Phase 8 **still stops** after one attempt and persists the **concrete** failure (e.g. `PROVIDER_TIMEOUT`, `SCHEMA_VALIDATION_ERROR`), not `*_EXHAUSTED`. Exhausted codes are owned by the loops that actually retry (Phases 9–10). | Avoid lying about exhaustion when no retry ran. |
| D10 | Unknown schema → `SCHEMA_NOT_FOUND`. Disabled → `SCHEMA_VERSION_DISABLED`. Both: persist RECEIVED then REJECTED/FAILED as the repository API allows; **zero** provider calls; **zero** prompt builds. If `record_request` itself fails, `PERSISTENCE_ERROR` and still no provider call. | FR-004; §8.6 RECEIVED→REJECTED. |
| D11 | Fake repository is an **event log** (`record_request`, `record_attempt`, `complete_success`, `complete_failure`). Payloads passed to it are metadata only: schema, counters, failure code, issue codes/paths, usage tokens. **Never** raw `command.input`, raw provider JSON, emails, or repair prompts. | FR-018 / A-02 privacy. |
| D12 | `complete_success` retry: call up to **3** times; **no sleep** in this phase (short jitter is Phase 12). If all fail → `PERSISTENCE_ERROR`, do not return `GenerationResult`. `complete_failure` after a domain failure: best-effort persist; if the terminal failure write fails → `PERSISTENCE_ERROR` (do not convert a validation failure into a silent HTTP 200 later). | §6.1 / §8.5.10. |
| D13 | Telemetry: `Telemetry.emit(event, fields)` for `generation.received`, `generation.succeeded`, `generation.failed` with `request_id`, `schema_name`, `schema_version`, counters, `failure_code`. No input/output/email. Emit failures must not fail the request (adapter swallows — Phase 4 D16). | §16.1 slice; not Phase 14 exporters. |
| D14 | `request_id` from `IdFactory.request_id()` (`req_` + hex). Created before persist. | §14.1. |
| D15 | Default deadline **60s** from `clock.now()` (timezone-aware UTC). Do not read a client-supplied deadline. Settings may expose `request_deadline_seconds` in `1..=120` later; if Settings already has it, use it; otherwise hardcode 60 in the service with a named constant. | A-07. |
| D16 | No `infrastructure/` package in this phase. No `resilience.py`. Tests inject `FakeLLMProvider` as the `LLMProvider`. | Phase 9 owns the wrapper. |
| D17 | Prompt builder is the Phase 5 port. Tests inject `FakePromptBuilder` returning a fixed `(system, user)` message tuple. Orchestrator must not concatenate source text itself. | FR-005 / injection boundary stays in Phase 5. |
| D18 | Usage: copy `ProviderSuccess.usage` onto attempt persist metadata when present. Missing usage is `None`, not `0` invention. | §15.2 nullable tokens. |
| D19 | `BUSINESS_VALIDATION_ERROR` on first attempt: persist issues (codes + paths only, cap 20). Do not return trusted data. Customer no-op validator never produces issues for schema-valid profiles. | A-01 / Phase 2. |
| D20 | Refusal / content policy / provider auth: one call, stop, persist, return that `Failure`. Do not disguise as validation. | §19. |
| D21 | Orchestrator has **no** schema-specific branches and **no** knowledge of the four issue codes. | §6.4. |
| D22 | Do not add `CANCELLED` or `IDEMPOTENCY_CONFLICT` codes. | Phase 4 D22 / §12. |

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/application/structured_generation.py` | `StructuredGenerationService`. |
| `src/structured_output_gateway/application/results.py` | `GenerationResult`, `GenerationMetadata`, `GenerationOutcome` type alias. |

### 4.2 New tests / fakes

| File | Contents |
|---|---|
| `tests/fakes/provider.py` | Scriptable `FakeLLMProvider`: queue of `ProviderSuccess` / `ProviderError`. Counts calls. Records last `ProviderRequest`. |
| `tests/fakes/repository.py` | Event-log `FakeRepository`. Can fail `record_request` / `complete_success` / `complete_failure` on command. Asserts no raw input stored. |
| `tests/fakes/clock.py` | Frozen / stepped `FakeClock`. |
| `tests/fakes/ids.py` | `FakeIdFactory` returning a stable `req_test`. |
| `tests/fakes/prompts.py` | `FakePromptBuilder` — records `initial` calls; `repair` must **not** be invoked in Phase 8 (assert). |
| `tests/fakes/telemetry.py` | Recording `FakeTelemetry`. |
| `tests/unit/test_structured_generation.py` | Scenario matrix §5. |

Reuse Phase 7 pipeline (real, with schema-valid fixtures) **or** a tiny `FakePipeline` only if a test needs to inject a classified failure without depending on JSON shape. Prefer the **real pipeline + fixture JSON** for the three-schema success tests.

### 4.3 Modified

| File | Change |
|---|---|
| `tests/unit/test_domain_imports.py` | Application module must still fail the forbidden-import scan. |
| `AGENTS.md` | Only when **implementing**, not when filing this plan: Phase 8 in progress / complete; next Phase 9. |

### 4.4 Do not create

`infrastructure/providers/resilience.py`, `api/routes/generations.py`, repair prompt snapshots, Alembic, Docker, metrics exporters, extra `FailureCode`s.

---

## 5. Scenario Matrix

These are the Phase 8 slice of §18.2 / §19. Rows 2–5 and 6–7 of §18.2 (malformed-then-valid, schema-invalid-then-valid, business-then-valid, repeated invalid, timeout-then-valid, retries-until-exhaustion) are **Phase 9/10**. Do not implement them here.

### 5.1 Happy path (§18.2 #1)

| Schema | Fake payload | Expected |
|---|---|---|
| `customer_profile` / `"1"` | `tests/fixtures/examples/customer_profile/valid-spec.json` | `GenerationResult`; metadata `(1,1,0,0,False)`; `data` matches canonical dump |
| `invoice_extraction` / `"1"` | valid-spec fixture | same; money remains 2-dp **strings** |
| `support_ticket` / `"1"` | valid-spec fixture | same; enums unchanged |

Also assert:

- `FakePromptBuilder.initial` called once; `repair` never.
- `FakeLLMProvider.calls == 1`.
- Request used `provider_schema`, `temperature == 0`.
- Repository events: `record_request` (RECEIVED) **then** `record_attempt` **then** `complete_success`.
- Telemetry: succeeded event, no input text.

### 5.2 Reject before spend (FR-004)

| Input | Provider calls | Prompt builds | Failure code |
|---|---:|---:|---|
| unknown name | 0 | 0 | `SCHEMA_NOT_FOUND` |
| unknown version | 0 | 0 | `SCHEMA_NOT_FOUND` |
| disabled version (test registry) | 0 | 0 | `SCHEMA_VERSION_DISABLED` |

### 5.3 Persist fail-closed (A-02, §18.2 #10 slice)

| Setup | Provider calls | Outcome |
|---|---:|---|
| `record_request` raises `PersistenceFailed` | 0 | `PERSISTENCE_ERROR` |
| valid generation; `complete_success` fails 3 times | 1 | `PERSISTENCE_ERROR`; **no** `GenerationResult` |
| valid generation; `complete_success` fails twice then succeeds | 1 | `GenerationResult`; persist attempts 3 |

### 5.4 First-attempt stop (no loop)

| Fake | `decide` would return | Phase 8 terminal code | Provider calls | Sleeps |
|---|---|---|---:|---:|
| `ProviderError(kind=timeout)` | `provider_retry` | `PROVIDER_TIMEOUT` (not exhausted) | 1 | 0 |
| `ProviderError(kind=rate_limit)` | `provider_retry` | `PROVIDER_RATE_LIMIT` | 1 | 0 |
| `ProviderError(kind=auth)` | `stop` | `PROVIDER_AUTH_ERROR` | 1 | 0 |
| `ProviderError(kind=refusal)` | `stop` | `PROVIDER_REFUSAL` | 1 | 0 |
| malformed / pipeline parse fail | `validation_repair` | `JSON_PARSE_ERROR` | 1 | 0 |
| schema-invalid object | `validation_repair` | `SCHEMA_VALIDATION_ERROR` | 1 | 0 |
| invoice totals wrong (schema-valid) | `validation_repair` | `BUSINESS_VALIDATION_ERROR` | 1 | 0 |
| `ProviderError(kind=unavailable)` | `provider_retry` | `PROVIDER_UNAVAILABLE` | 1 | 0 |

Assert `FakePromptBuilder.repair` is never called. Assert no `time.sleep` / `asyncio.sleep`.

### 5.5 Privacy / layering

| Check | Expected |
|---|---|
| repository events | no `command.input`, no email string, no raw provider dump |
| `Failure.public_message` | catalog constant; no exception text |
| orchestrator source | no `openai`, `sqlalchemy`, `fastapi`, schema-name branches |
| extra fields in provider JSON | schema failure; not stripped and accepted |

### 5.6 HTTP regression

| Call | Expected |
|---|---|
| POST `/v1/generations` | 404 |
| GET `/v1/schemas` with auth | Phase 3 contract unchanged |
| `/health/live` | 200, no auth |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
@dataclass(frozen=True, slots=True)
class GenerationMetadata:
    logical_attempts: int
    provider_calls: int
    validation_retries: int
    provider_retries: int
    repaired: bool

@dataclass(frozen=True, slots=True)
class GenerationResult:
    request_id: str
    schema_name: str
    schema_version: str
    data: Mapping[str, Any]
    metadata: GenerationMetadata

GenerationOutcome = GenerationResult | Failure


class StructuredGenerationService:
    def generate(self, command: GenerationCommand) -> GenerationOutcome:
        ...
```

Happy-path control flow (comments are the phase boundary):

```text
resolve schema                    # fail → SCHEMA_* ; still RECEIVED if persist works
init budget + deadline            # 60s, 5 calls, 2 provider retries, 2 repairs — unused loops
record_request RECEIVED           # fail → PERSISTENCE_ERROR, no generate
messages = prompts.initial(...)
outcome = provider.generate(...)  # exactly once
pipeline.run(...)                 # trusted model or Failure
if trusted:
    complete_success (≤3 tries)
    return GenerationResult
else:
    decide(failure, budget, now)  # recorded; action NOT executed
    complete_failure
    return Failure
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task. **Do not start Task 1 if Phases 4–7 are incomplete.**

### Task 1: Pre-flight

- [ ] Confirm Phase 4–7 modules exist and `pytest -q` is green.
- [ ] Restate: no resilience wrapper, no repair loop, no generate HTTP route.

### Task 2: Result types + fakes

- [ ] `GenerationResult` / `GenerationMetadata`.
- [ ] Fakes: provider, repository, clock, ids, prompts, telemetry.
- [ ] Commit.

### Task 3: Happy path — customer_profile

- [ ] Failing test: one success through fakes, counters exact, canonical `data`.
- [ ] Minimal `StructuredGenerationService` for that path.
- [ ] Green. Commit.

### Task 4: Happy path — remaining schemas

- [ ] Invoice + support ticket parametrize. No schema `if` in the service.
- [ ] Green. Commit.

### Task 5: Reject before spend

- [ ] Unknown / disabled; provider `calls == 0`; prompt `initial` not called.
- [ ] Green. Commit.

### Task 6: Persist fail-closed

- [ ] RECEIVED write failure.
- [ ] Success write 3-failure → no payload.
- [ ] Success write fail-fail-ok → payload.
- [ ] Green. Commit.

### Task 7: First-attempt classified stop

- [ ] Matrix §5.4. `decide` is invoked (spy) but loops do not run.
- [ ] Green. Commit.

### Task 8: Privacy + import boundary + HTTP regression

- [ ] Repository log has no source text.
- [ ] Forbidden imports.
- [ ] POST generate still 404.
- [ ] Green. Commit.

### Task 9: Gates + close-out

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Diff review: no Phase 9/10/11 theft.
- [ ] Fill learning table in the PR.
- [ ] `AGENTS.md`: Phase 8 complete; next Phase 9 Provider Resilience.

---

## 8. Verification Checklist

- [ ] Three schemas, first-attempt success, metadata `(1,1,0,0,False)`.
- [ ] Canonical JSON from the model, not the provider mapping identity.
- [ ] Unknown/disabled: 0 provider calls, 0 prompt builds.
- [ ] RECEIVED before spend; RECEIVED failure → no spend.
- [ ] `complete_success` 3 failures → `PERSISTENCE_ERROR` and no result payload.
- [ ] Transient provider error: 1 call, 0 sleeps, concrete code not `PROVIDER_RETRY_EXHAUSTED`.
- [ ] Parse/schema/business error: 1 call, no `repair` prompt, concrete code not `VALIDATION_RETRY_EXHAUSTED`.
- [ ] Refusal is not classified as validation.
- [ ] No schema-name branching in `structured_generation.py`.
- [ ] No raw input in repository events or telemetry fields.
- [ ] POST `/v1/generations` 404.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why is the orchestrator a service and not a FastAPI route? | |
| Why classify and `decide` in Phase 8 if we do not retry yet? | |
| Why persist RECEIVED before the LLM call? | |
| Why must a successful model not be returned if `complete_success` fails? | |
| Simpler alternative rejected (`route` calls OpenAI then `model_validate`)? | |
| What production metric later reveals first-attempt success? (`structured_generation_success_total{outcome=first_attempt}` — **do not add metrics this phase**) | |

---

## 10. Risks / Watch-outs

- **Phase 9 theft.** Any `sleep`, jitter, `Retry-After`, or second `provider.generate` for the same logical attempt is out of bounds.
- **Phase 10 theft.** Any second prompt, issue-hash, or `logical_attempts == 2` success is out of bounds.
- **Phase 11 theft.** No generate route, no envelope JSON, no rate limiter.
- **Exhausted codes too early.** Returning `PROVIDER_RETRY_EXHAUSTED` after one timeout teaches the wrong public contract.
- **Pipeline inlined.** Copying Pydantic validation into the service collapses §10.3.
- **Leaky persist.** Putting `command.input` on the repository event violates FR-018 even in a fake.
- **Schema switches.** `if command.schema_name == "invoice_extraction"` is a maintainability failure (§6.4).

---

## 11. Explicitly Not Done When Phase 8 Ends

Not done because one schema returned JSON in a unit test.

Not done if:

- a second provider call happens on timeout;
- a repair prompt is built;
- POST `/v1/generations` works;
- `infrastructure/providers/resilience.py` exists;
- trusted data is returned without `complete_success`;
- FastAPI/SDK/SQLAlchemy leaked into `application/` or `domain/`.

Stop at the phase boundary and request review. Next: **Phase 9 — Provider Resilience** (`Implementation/Phase 9 implementation.md`).
