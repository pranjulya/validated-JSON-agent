# Phase 8 — Orchestrator Happy Path: Implementation Plan

> **Document role:** Executable Phase 8 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.
> **Status:** Ready to implement (Grok, 2026-08-24).
> **Source of truth:** `Implementation.md` §22 Phase 8, §8.5 orchestrator, §6.2 deadline / 60 s default, A-07 / A-14, FR-003–004 / FR-006 / FR-008–009 / FR-014–015, §18.x fake-provider tests, §20 layout, §25.
> **Depends on:** Phase 1 models + Phase 3 registry / `SchemaDefinition`; Phase 4 `Failure` / `GenerationCommand` / ports (`LLMProvider`, `Clock`, `IdFactory`); Phase 5 `PromptBuilder.initial`; Phase 6 `SchemaProjector` capability + adapter types; Phase 7 `run_pipeline` + `PipelineSuccess`.

For agentic workers: work this phase only. Do not scaffold Phase 9+ (no repair/retry loops, no failure/repair distinction beyond the happy path, no persistence, no POST `/v1/generations`). Steps use checkbox (`- [ ]`) syntax.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `StructuredGenerationService` that orchestrates one logical attempt: resolve schema → build initial prompt → call `LLMProvider.generate` once → run `run_pipeline` → return a trusted `GenerationResult`. Every validation failure is classified and returned as a `GenerationFailure`.

**Success criteria (all demonstrable):**

1. `StructuredGenerationService(command, clock, ids, provider, registry)` accepts `GenerationCommand` (§8.2 + `provider_alias` from Phase 4). Unknown/disabled schemas → `GenerationFailure` with `SCHEMA_NOT_FOUND` / `SCHEMA_VERSION_DISABLED` before any prompt or provider call.
2. Valid input for **each** V1 schema returns `GenerationResult` on a normal provider success: `canonical_json == model.canonical_json()` for the spec examples, and `model` is the registered Pydantic instance.
3. Provider error (`ProviderError`) → classified `Failure` (typed, §12) with the provider's kind-derived code; not swallowed as validation error. No second provider call is made this phase.
4. Parse / schema / business failures from the Phase 7 pipeline → classified `Failure` with the matching `FailureCode` and `attempt == 1` (no validation repair this phase; Phase 10 owns it).
5. `GenerationResult` frozen: `request_id: str` (`req_` prefix), `schema_name`, `schema_version`, `model: CanonicalModel`, `canonical_json: str`, `attempts: int = 1`, `provider_calls: int = 1`, `usage: Usage | None`.
6. Single-call guarantee: every code path calls `LLMProvider.generate` **at most once** (fakes count calls). Invalid schema keys and resolution failures make **zero** calls.
7. Domain `__init__.py` and `application/` still do not import FastAPI / `openai` / SQLAlchemy. Orchestrator is pure application logic with injected ports.
8. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy --strict`, `pytest`. POST `/v1/generations` stays **404**; no `infrastructure/` provider is constructed in this phase (fakes only).
9. Budgets: `RetryBudget` is created with the §13.2 defaults (validation repairs 2, provider retries 2, logical attempts 3, provider calls 5, persist retries 3, 60 s deadline) but **not consumed** by retry — Phase 9 owns `decide()`. The 60 s default and the allocation are tested, but no budget-exhaustion stop is reachable on the happy path.

---

## 2. In Scope / Out of Scope

**In scope**

- `application/structured_generation.py` — `StructuredGenerationService`, `GenerationResult`, `GenerationFailure`, budget defaults.
- Orchestrator tests with fakes: 3 happy-path schemas + provider-error path + parse/schema/business fail paths + unknown/disabled early returns.
- Import-boundary preservation for `domain/` and `application/`.
- Outcome union: `GenerationOutcome = GenerationResult | GenerationFailure` (call site does `isinstance`).

**Out of scope**

- Provider resilience (`RetryPolicy.decide`, full jitter, deadline propagation to the port is done but not looped) → Phase 9.
- Validation repair / `PromptBuilder.repair` / no-progress hash → Phase 10.
- POST `/v1/generations` HTTP, rate/concurrency limits → Phase 11.
- Persistence (`RECEIVED` / `complete_success` / 3× retry + fail closed, A-02) → Phase 12.
- Idempotency → Phase 13; metrics/logs/spans → Phase 14.
- Changing Phase 1 field contracts, Phase 2 issue codes, Phase 6 projection, or Phase 4 failure codes.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Orchestrator shape: `__init__(self, registry: SchemaRegistry, provider: LLMProvider, clock: Clock, id_factory: IdFactory, max_output_tokens: int = 4000, deadline_seconds: int = 60)` and `async def generate(self, command: GenerationCommand) -> GenerationOutcome` (or `def generate` sync — **lock sync** for Phase 8 since the port is sync fakes; Phase 9’s async wrapper is a later ADR). | Fakes in tests are sync. Keep the happy-path call one `provider.generate(...)` call, not an async stack divergence. |
| D2 | `GenerationCommand` is taken from `application/commands.py` (frozen `schema_name`, `schema_version`, `input: str`, `provider_alias` / `model_alias` defaults). No HTTP types. | Phase 4 D17. |
| D3 | Outcome types (frozen `@dataclass(slots=True)`):

```python
GenerationResult(request_id, schema_name, schema_version, model, canonical_json, attempts, provider_calls, usage)
GenerationFailure(request_id, schema_name, schema_version, failure: Failure, attempts, provider_calls, usage)

GenerationOutcome = GenerationResult | GenerationFailure
``` | Single return shape. `request_id` always present; `failure.public_message` is stable. |
| D4 | Id: `request_id = id_factory.request_id()` where `IdFactory.request_id()` returns `req_` + ULID or UUID hex (test verifies prefix `req_` + hex/ulid charset). Stored on both result and failure. | Tests pin prefix + hex/ulid grammar; uniqueness is probabilistic, not collision-tested beyond fixture. |
| D5 | Deadline/budget: `deadline = clock.now() + timedelta(seconds=deadline_seconds)` (default `60`). `RetryBudget(deadline=deadline, ... defaults)` is allocated but **not branched on** — only used to prove the budget exists and to pass `deadline` into the `ProviderRequest`. Phase 9 will call `decide()` inside the loop. | A-07; §13.2 table. |
| D6 | Provider request mapping (single call): `ProviderRequest(schema_name=definition.key.name + "_v" + definition.key.version, model_alias=command.model_alias, json_schema=dict(definition.provider_schema), messages=({"role":"system","content": system}, {"role":"user","content": user}), max_output_tokens=max_output_tokens or definition.max_output_tokens, deadline=deadline, temperature=0)`. Messages are exactly `(system, user)` from `PromptBuilder.initial`. | D19 from Phase 6 (name form). `json_schema` is the provider-safe projection, not public discovery. |
| D7 | Flow (happy-path method):

```
key = SchemaKey(command.schema_name, command.schema_version)
definition = registry.resolve(key)    # SCHEMA_* failures → GenerationFailure
prompt = PromptBuilder.initial(definition, command.input)
request = ProviderRequest(...)
outcome = provider.generate(request)  # device under test in fakes
if isinstance(outcome, ProviderError):
    failure = FailureClassifier.classify(outcome)  # typed, not substring
    return GenerationFailure(..., failure=failure, attempts=1, provider_calls=1)
success = cast(ProviderSuccess, outcome)
result = run_pipeline(success, definition, command.input)
return GenerationResult(..., model=result.model, canonical_json=result.canonical_json, attempts=1, provider_calls=1, usage=success.usage)
``` | Preserves Phase 7’s raise-or-return contract; `BusinessInvalid`/`SchemaInvalid`/`ParseFailed` all `except` and `classify` to the same failure family. |
| D8 | No retry: `RetryPolicy.decide` is **not called** in Phase 8. A pipeline raise is a terminal failure. The orchestrator does not import `RetryPolicy` this phase. | Phase 9 / 10 own the retry domain; mixing in repair here would pre-implement §13.1 without the loop. |
| D9 | No persistence: the happy-path does not touch `GenerationRepository` (A-02's `RECEIVED` and 3× `complete_success` loop are Phase 12). Tests count only provider calls. | Postponing persistence avoids partial SQL work that later phases will overwrite. |
| D10 | No `ValidationIssue` wrapping beyond what the pipeline already emits — orchestrator does not cap to 20 again. | Phase 7 already capped to 20 and sorted at the source. |
| D11 | Counting: `attempts` and `provider_calls` are both `1` on success *and* on failure in Phase 8. Tests pin both fields via a `CountingProvider` fake wrapping the success/error fake. | Phase 9's loop will increment them; pin them now so the increment is visible against `1`. |
| D12 | Change-detection: no telemetry/metrics this phase; `Telemetry` import not required. | Phase 14. |

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/application/structured_generation.py` | `GenerationResult`, `GenerationFailure`, `StructuredGenerationService` (+ `Discovery` import of `SchemaKey`/`Lifecycle` only). |

### 4.2 Modified source

| File | Change |
|---|---|
| `AGENTS.md` | Phase 8 in progress / complete when checklist passes; next Phase 9 Provider Resilience. |
| `Implementation.md` | No edit — §22 Phase 8's three-line stub is intentionally left; this file is the Phase 8 plan. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_orchestrator.py` | Fake provider/clock/ids fixtures + scenarios §5. |

### 4.4 Do not create

`application/structured_generation_retry.py`, large resilience module, POST `/v1/generations`, prompt-only mode flag, infrastructure work.

---

## 5. Scenario Matrix (every row is a test)

Let `FIXTURES = Path("tests/fixtures/examples")` and `_success(payload|text)` helper wraps `ProviderSuccess(usage=Usage(), provider_request_id=None, finish_reason="stop", refused=False)`.

### 5.1 Happy path (all three V1 schemas)

| Scenario | Expected |
|---|---|
| `invoice_extraction` spec example as payload `{"invoice_number":"INV-101", …}` | `GenerationResult`; `canonical_json` equals Phase 1 dump for that fixture; `attempts==1`, `provider_calls==1` |
| `customer_profile` spec example `{"name":"A", "email":"a@b.co", "age":35}` | `GenerationResult`; same canonical assertions |
| `support_ticket` spec example `{"title":"Possible breach", "category":"security", …}` | `GenerationResult`; same canonical assertions |

### 5.2 Early failures (before any provider call)

| Scenario | Expected |
|---|---|
| `GenerationCommand(schema_name="unknown", schema_version="1", input="…")` | `GenerationFailure` with `failure.code == SCHEMA_NOT_FOUND`; provider call count `0` |
| `GenerationCommand("customer_profile","999",…)` | `SCHEMA_NOT_FOUND`; `0` calls |
| `GenerationCommand("customer_profile","1",…)` where registry entry is `Lifecycle.disabled` (build a `RegistryBuilder` probe) | `SCHEMA_VERSION_DISABLED`; `0` calls |

### 5.3 Provider-side path

| Scenario | Expected |
|---|---|
| `provider.generate` returns `ProviderError(RateLimitError)` | `GenerationFailure` with `PROVIDER_RATE_LIMIT`; single call only |
| `provider.generate` raises a non-`ProviderError` subclass (should not happen; adapter normalizes — fake doing it proves typed path) | falls through to `INTERNAL_ERROR` only if the `except Exception` on `generate` exists — **do not add that this phase**; let unknown exceptions fail tests (they reveal a fake that broke the port contract). |

### 5.4 Pipeline-side paths

| Scenario | Expected |
|---|---|
| Payload `null` and text `'{} not JSON'` | `GenerationFailure` `JSON_PARSE_ERROR`; classified from `ParseFailed` |
| Payload with `extra: true` on `customer_profile` | `GenerationFailure` `SCHEMA_VALIDATION_ERROR` with `issues` of length 1 and `path == "extra"` |
| Valid invoice payload but `total` violates `INVOICE_TOTAL_MISMATCH` | `GenerationFailure` `BUSINESS_VALIDATION_ERROR` with `path == "total"` |
| Valid `security`+`low` support ticket payload | `GenerationFailure` `BUSINESS_VALIDATION_ERROR` with `SECURITY_TICKET_PRIORITY_TOO_LOW` |

### 5.5 Counters & identity

| Scenario | Expected |
|---|---|
| Any path above | `attempts` and `provider_calls` are `1` (success or failure) and `0` for early schema-key failures |
| `request_id` format | `req_` + hex (or ULID) pattern, deterministic length |

### 5.6 Anti-regression

| Scenario | Expected |
|---|---|
| Phase 1–7 tests | green |
| `domain/` import scan | still no `fastapi` / `openai` |
| `POST /v1/generations` | still **404** |
| `mypy --strict` | green in `application/` |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
from dataclasses import dataclass
from typing import Literal

@dataclass(frozen=True, slots=True)
class GenerationResult:
    request_id: str
    schema_name: str
    schema_version: str
    model: CanonicalModel
    canonical_json: str
    attempts: int
    provider_calls: int
    usage: Usage | None

@dataclass(frozen=True, slots=True)
class GenerationFailure:
    request_id: str
    schema_name: str
    schema_version: str
    failure: Failure
    attempts: int
    provider_calls: int
    usage: Usage | None

type GenerationOutcome = GenerationResult | GenerationFailure

class StructuredGenerationService:
    def __init__(self, *, registry, provider, clock, id_factory, deadline_seconds: int = 60) -> None: ...
    async def generate(self, command: GenerationCommand) -> GenerationOutcome: ...

def build_generation_request(
    command: GenerationCommand,
    definition: SchemaDefinition,
    prompt: Prompt,
    deadline: datetime,
) -> ProviderRequest:
    ...
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task.

### Task 1: Pre-flight

- [ ] `pytest -q` green on Phases 0–7.
- [ ] Restate: no retry/repair, no persistence, no generate HTTP, no `RetryPolicy`.

### Task 2: Orchestrator + outcomes

- [ ] Failing tests §5.1–5.4 (expect orchestration against fakes).
- [ ] Implement `application/structured_generation.py` (resolve → prompt → provider → pipeline → classify → union).
- [ ] Outcome types frozen; no branch on `RetryPolicy`.
- [ ] Green. Commit.

### Task 3: Counters, ids, and boundary

- [ ] Add `CountingProvider` fixture to existing orchestrator test file (₵1 wrap already suffices).
- [ ] Fails: unknown/disabled count 0, valid count 1.
- [ ] impl already covers counters; wire `request_id` from `IdFactory` if not yet.
- [ ] Green. Commit.

### Task 4: Gates

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Grep: no `openai` import under `domain/` / `application/` / `ports/`; prompt builder is used exactly as `PromptBuilder.initial`.
- [ ] No generate route.

### Task 5: Close-out

- [ ] Diff review: no unrelated refactors; no real provider keys; no permissive `except Exception` that would swallow a broken fake.
- [ ] `AGENTS.md`: Phase 8 complete when checklist passes; next Phase 9 Provider Resilience.
- [ ] Fill §9 learning table.

---

## 8. Verification Checklist (§25.4)

- [ ] All three V1 schemas return `GenerationResult` with trusted `canonical_json`.
- [ ] Provider errors are classified by **exception type / status**, not substring.
- [ ] Pipeline failures are classified (parse / schema / business) and become `GenerationFailure`.
- [ ] Unknown/disabled → `SCHEMA_*` before any provider call.
- [ ] `attempts` / `provider_calls` exact (0 or 1 this phase).
- [ ] `request_id` has `req_` prefix.
- [ ] No resilience/repair code; no generate HTTP; no persistence.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why does the orchestrator own deadlines and attempts, not the adapter? | The adapter is stateless; only the orchestrator knows whether a failure is retryable vs terminal. |
| Why is the happy-path single-attempt at all? | Cheap “trust chain ends” checkpoint: if one good generation cannot even return a result, Phase 9’s loop will not rescue it. |
| Why classify even parse failures? | Typed classification lets retry/repair policies stop vs retry without parsing free text. |
| Why not persist audit records yet? | Phase 12’s `RECEIVED` and 3× `complete_success` retry change the orchestrator’s contract; postponing avoids rewriting this green state. |
| Why `model` + `canonical_json` both on the result? | Downstream needs typed access *and* a byte-stable payload for hashes, idempotency, and no-progress detection (later). |
| Simpler alternative rejected (one `if/else` happy-path in the API route)? | API would then own prompt logic and validation ordering; §8.5 exists to keep that out of the route. |
| Future metric? (`structured_generation_requests_total{…}`) — **do not add this phase** | Count requests by schema/status in Phase 14 without high-cardinality labels. |

---

## 10. Risks / Watch-outs

- **Phase 9/10 theft.** No `while failure.retry_domain != "stop"`, no `sleep`, no `PromptBuilder.repair`, no hash.
- **Mutable `canonical_json`.** Use `model.canonical_json()`, not provider `text`.
- **Phase 4 test breakage.** Classify `ParseFailed` → `JSON_PARSE_ERROR` exactly as Phase 7 already does.
- **Permit-any-key registry.** Keep `build_default_registry()` exactly three keys in production; probe/disabled only in tests.
- **Silently swallowing a broken fake.** An unknown `Exception` from `generate` should **not** become `INTERNAL_ERROR` in Phase 8; let it fail the test (reveals a bad fake that violated the port).

---

## 11. Explicitly Not Done When Phase 8 Ends

Not done if:

- any invalid fixture returns `GenerationResult`;
- classified `Failure` loses its `layer`/`http_status` or leaks `doc`/`stack` into `public_message`;
- canonical JSON comes from provider `text` rather than the validated model;
- generate HTTP exists;
- `RetryPolicy` is called or provider is called twice on a single command.

Stop at the phase boundary and request review.
