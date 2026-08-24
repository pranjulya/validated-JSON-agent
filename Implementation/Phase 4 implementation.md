# Phase 4 — Application Ports and Failure Model: Implementation Plan

> **Document role:** Executable Phase 4 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Implemented (Codex, 2026-08-24).
> **Source of truth:** `Implementation.md` §22 Phase 4, §8.1–8.4 layering/types/ports, §12 failure taxonomy, §13.1–13.2 retry domains and budgets (types only), §14.3 envelope, §18.1 classifier tests, §20 layout, §25, A-02 / A-07.  
> **Depends on:** Phase 3 registry exceptions (`SchemaNotFound`, `SchemaVersionDisabled`) and the §14.3 envelope helper.  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **interfaces + taxonomy**, not the orchestrator, adapter, or retry loop.

For agentic workers: work this phase only. Do not implement POST `/v1/generations`, prompt builder, OpenAI SDK adapter, SQLAlchemy, Alembic, OpenTelemetry exporters, or sleep/backoff. Steps use checkbox (`- [ ]`) syntax.

---

## 1. Outcome and Measurable Success Criteria

**Build:** provider / repository / clock / telemetry **ports** (Protocols), normalized request/result types, and the **complete** §12 failure taxonomy with HTTP mapping and retry disposition.

**Learn:** dependency inversion and typed failure design. Orchestrator (later) classifies first; it never `except Exception: retry`.

**Success criteria (all demonstrable):**

1. Every named §12 code exists as a frozen catalog entry: layer, retry domain, typical HTTP, public message, `retryable` flag for the **envelope** (client-visible).
2. `FailureClassifier` maps **typed** inputs (registry exceptions, issue lists, provider error kinds) — **never** substring matching on exception messages.
3. `RetryPolicy.decide(failure, budget)` is a **pure** function (no sleep, no I/O). Tests cover every catalog code × exhausted vs remaining budget.
4. Ports are `typing.Protocol`s under `ports/`. No `infrastructure/` package. No provider SDK import.
5. `GenerationCommand`, `ProviderResult` / `ProviderFailure`, `RetryBudget`, `Failure` exist as immutable types.
6. Phase 3 HTTP still green: 401/404/409 envelopes now **sourced from the catalog** (same codes/status). POST `/v1/generations` still 404.
7. Domain + ports do not import FastAPI, SQLAlchemy, OpenTelemetry, or OpenAI.
8. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- `domain/failures.py` — catalog, `Failure`, `FailureCode`, `RetryDomain`, `FailureLayer`.
- `domain/policies.py` — `RetryBudget` + pure `RetryPolicy.decide`.
- `FailureClassifier` (same module as failures, or `domain/classifier.py` if it stays small — prefer **one** `failures.py` unless it exceeds ~200 lines).
- `application/commands.py` — `GenerationCommand`.
- `ports/provider.py`, `ports/repository.py`, `ports/telemetry.py`, `ports/time.py`.
- Normalized provider/result types used by those ports (keep next to the port or in `domain/types.py` if shared).
- Tests: one row per §12 code; classifier; decide(); Phase 3 handlers wired to catalog.
- Optional: in-test fakes that **implement** the Protocols (not production adapters).

**Out of scope**

- `StructuredGenerationService` / generation loop → Phase 8–10.
- Prompt templates / injection boundary → Phase 5.
- OpenAI-compatible adapter, timeouts, SDK mapping → Phase 6.
- Parser / Pydantic-issue normalization pipeline → Phase 7.
- Resilience wrapper, jitter, `asyncio.sleep`, cancellation → Phase 9.
- Repair prompts / no-progress hash → Phase 10.
- POST `/v1/generations`, rate limits, payload limits → Phase 11.
- PostgreSQL repository implementation, migrations → Phase 12.
- Idempotency / AES-GCM → Phase 13. **Do not add `IDEMPOTENCY_CONFLICT` to the catalog** (not in §12; Phase 13 + ADR if needed).
- Real logs/metrics/traces exporters → Phase 14.
- `/health/ready`, Docker → Phase 16.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | `FailureCode` is `enum.StrEnum` with **exactly** the 22 named §12 codes. No extras. | Taxonomy is a public contract. The earlier “23” prose was an editorial miscount; the explicit catalog rows are authoritative. |
| D2 | `RetryDomain`: `never`, `provider_retry`, `validation_repair`, `stop`. | §13.1 two retry domains + never + exhausted-stop. |
| D3 | Catalog table (code → layer, domain, http, public_message, envelope_retryable). Single source. API and classifier read it. | Phase 3 hardcoded strings would drift. |
| D4 | `Failure` is frozen: `code`, `layer`, `retry_domain`, `http_status`, `public_message`, `envelope_retryable`, `cause_code: FailureCode \| None` (last concrete cause when terminal is `*_EXHAUSTED`), `issues: tuple[ValidationIssue, ...]`. **No** `internal_exception` field on the public object; classifier logs/keeps cause locally only if tests need `cause_code`. | §12: internals never cross the API; `RETRY_EXHAUSTED` is not the root cause. |
| D5 | Envelope `retryable` is **client** guidance, not “the gateway will retry.” Map: provider-retry codes `True` (503/504); `RATE_LIMITED_BY_GATEWAY` `True`; everything else `False` including validation-repair (client must not hammer). | §14.3 `retryable`; 422-after-exhaustion is not client-retry. |
| D6 | HTTP: use the “Typical HTTP” column. `PROVIDER_RETRY_EXHAUSTED`: **504** if `cause_code == PROVIDER_TIMEOUT`, else **503**. | §12 503/504 split. |
| D7 | `BUSINESS_VALIDATION_ERROR`: domain `validation_repair` if **any** issue has `repairable=True`; `never` if issues exist and **all** are `repairable=False`; empty issues → do not classify as business (test that). | §12 “Repair only when issue says repairable.” |
| D8 | Classifier inputs are a closed union, e.g. `SchemaNotFound`, `SchemaVersionDisabled`, `ProviderErrorKind`, `ParseFailed`, `SchemaInvalid`, `BusinessInvalid`, `DeadlineExceeded`, `PersistenceFailed`, `AuthFailed`, plus a last-resort `INTERNAL_ERROR` for unknown `BaseException`. **Never** `if "timeout" in str(exc)`. | §12 / §25.3. |
| D9 | `RetryBudget` frozen with defaults from §13.2: `validation_repairs_remaining=2`, `provider_retries_remaining=2` (per transient streak — expose as `provider_retries_remaining`), `provider_calls_remaining=5`, `logical_attempts_remaining=3`, `deadline` as `datetime` (UTC), `persist_retries_remaining=3`. Helpers `with_provider_call()`, `with_validation_repair()` return **new** instances (no mutation). | A-07; immutability. |
| D10 | `RetryPolicy.decide(failure, budget, now) -> RetryAction` where `RetryAction` is `stop` / `provider_retry` / `validation_repair`. Pure. If `now >= deadline` → `stop` with implied `DEADLINE_EXCEEDED` **only as the action**; do not mutate Failure. If domain is `never` or `stop` → `stop`. If `provider_retry` but `provider_calls_remaining==0` or `provider_retries_remaining==0` → `stop`. If `validation_repair` but `logical_attempts_remaining<=1` or repairs remaining 0 → `stop`. **No sleep.** | Policy without the Phase 9 wrapper. |
| D11 | Ports are Protocols in `ports/`. Implementations in this phase: **none** in `src/` except maybe `SystemClock` is tempting — **do not**. Tests supply fakes. | Avoid “one adapter now” that becomes production. |
| D12 | `LLMProvider.generate(request: ProviderRequest) -> ProviderOutcome`. `ProviderRequest` holds `messages: tuple[Mapping[str, str], ...]`, `json_schema: Mapping[str, Any]`, `model_alias: str`, `temperature: float` (V1 always `0` as a field default), `max_output_tokens: int`, `deadline: datetime`. Do **not** create `PromptBuilder`. | Phase 5 fills messages; Phase 6 fills the adapter. |
| D13 | `ProviderOutcome` is a union: `ProviderSuccess` (payload `Mapping[str, Any] \| None`, text `str \| None`, usage, provider_request_id, finish_reason, refused: bool) **or** `ProviderError` (kind enum: `auth`, `bad_request`, `rate_limit`, `timeout`, `unavailable`, `refusal`, `content_policy`, `unknown`). | §10.1 normalized result. |
| D14 | `GenerationRepository` Protocol: `record_request`, `record_attempt`, `complete_success`, `complete_failure` — signatures take structured metadata dicts/dataclasses, **not** raw input/output. Raise a domain `PersistenceFailed` on hard failure (classifier maps to `PERSISTENCE_ERROR`). | A-02 later; Phase 4 only the port. |
| D15 | `Clock` Protocol: `now() -> datetime` (timezone-aware UTC). `IdFactory` Protocol: `request_id() -> str` (`req_` + hex). Both in `ports/time.py`. | §8.1 clock + IDs; one file. |
| D16 | `Telemetry` Protocol: `emit(event_name: str, fields: Mapping[str, object]) -> None`. Must not raise into the caller (document that adapters swallow). No-op fake in tests. **No** metric label with request id/email. | §8.3; Phase 14 implements export. |
| D17 | `GenerationCommand` frozen: `schema_name`, `schema_version`, `input: str`, `provider_alias: str = "default"`, `model_alias: str = "default"`. No HTTP types. | §14.2 / §8.2. |
| D18 | Reuse Phase 2 `ValidationIssue`. Classifier for schema/parse may accept empty issues. | Do not duplicate issue shape. |
| D19 | Wire `api/errors.py` + `api/auth.py` to `catalog[code]` for message/http/retryable. Behavior unchanged for 401/404/409. | One table. |
| D20 | Public messages are short constants (e.g. `"Schema not found."`). Tests pin exact strings so they stay stable. | §12. |
| D21 | No FastAPI in `domain/` or `ports/`. Classifier tests are unit tests constructing exceptions/issues. | §6.4. |
| D22 | Do not add `IDEMPOTENCY_CONFLICT`, `CANCELLED`, or other extra codes. | §12 only. |

### Catalog (lock)

| Code | Layer | RetryDomain | HTTP | envelope_retryable |
|---|---|---|---:|---|
| `AUTHENTICATION_FAILED` | api | never | 401 | no |
| `FORBIDDEN` | api | never | 403 | no |
| `REQUEST_VALIDATION_ERROR` | api | never | 422 | no |
| `PAYLOAD_TOO_LARGE` | api | never | 413 | no |
| `RATE_LIMITED_BY_GATEWAY` | api | never | 429 | **yes** (client later) |
| `SCHEMA_NOT_FOUND` | registry | never | 404 | no |
| `SCHEMA_VERSION_DISABLED` | registry | never | 409 | no |
| `PROVIDER_AUTH_ERROR` | provider | never | 502 | no |
| `PROVIDER_BAD_REQUEST` | provider | never | 502 | no |
| `PROVIDER_RATE_LIMIT` | provider | provider_retry | 503 | yes |
| `PROVIDER_TIMEOUT` | provider | provider_retry | 504 | yes |
| `PROVIDER_UNAVAILABLE` | provider | provider_retry | 503 | yes |
| `PROVIDER_REFUSAL` | provider | never | 422 | no |
| `CONTENT_POLICY_ERROR` | policy | never | 422 | no |
| `JSON_PARSE_ERROR` | parsing | validation_repair | 422 | no |
| `SCHEMA_VALIDATION_ERROR` | validation | validation_repair | 422 | no |
| `BUSINESS_VALIDATION_ERROR` | domain | validation_repair or never (D7) | 422 | no |
| `VALIDATION_RETRY_EXHAUSTED` | orchestrator | stop | 422 | no |
| `PROVIDER_RETRY_EXHAUSTED` | resilience | stop | 503/504 (D6) | no |
| `DEADLINE_EXCEEDED` | orchestrator | stop | 504 | no |
| `PERSISTENCE_ERROR` | infrastructure | never* | 503 | no |
| `INTERNAL_ERROR` | unknown | never | 500 | no |

\*Persist retries are a **separate** bounded loop (A-02), not provider/validation retry. Disposition `never` for the *generation* retry policy. Tests assert `decide(...) == stop` for `PERSISTENCE_ERROR`. Persist-retry counter lives on `RetryBudget` for Phase 12.

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/failures.py` | Enums, catalog, `Failure`, `FailureClassifier`, public messages. |
| `src/structured_output_gateway/domain/policies.py` | `RetryBudget`, `RetryAction`, `RetryPolicy`. |
| `src/structured_output_gateway/application/commands.py` | `GenerationCommand`. |
| `src/structured_output_gateway/ports/__init__.py` | Re-export Protocols only. |
| `src/structured_output_gateway/ports/provider.py` | `ProviderRequest`, `ProviderSuccess`, `ProviderError`, `ProviderErrorKind`, `Usage`, `LLMProvider`. |
| `src/structured_output_gateway/ports/repository.py` | `GenerationRepository` + metadata dataclasses. |
| `src/structured_output_gateway/ports/telemetry.py` | `Telemetry`. |
| `src/structured_output_gateway/ports/time.py` | `Clock`, `IdFactory`. |

### 4.2 Modified

| File | Change |
|---|---|
| `api/errors.py` | Build envelope from `catalog` / `Failure`. Map `SchemaNotFound` / `SchemaVersionDisabled` via classifier. |
| `api/auth.py` | 401 body from catalog (`AUTHENTICATION_FAILED`). |
| `tests/unit/test_domain_imports.py` | Forbidden list already covers FastAPI/SDK; ensure `ports/` included in scan if not under `domain/` — **extend the scan to `ports/`** (and `application/`). |
| `AGENTS.md` | Phase 4 in progress / complete when checklist passes; next Phase 5. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_failures.py` | Parametrize all 22 named codes: http, domain, envelope_retryable, message stable. Exhausted HTTP 503 vs 504. |
| `tests/unit/test_classifier.py` | Each typed input → expected code; unknown `RuntimeError` → `INTERNAL_ERROR` and public message has no exception text; business repairable vs not; **anti-substring**: an exception whose message is `"timeout"` but type is `ProviderError(kind=auth)` → `PROVIDER_AUTH_ERROR`. |
| `tests/unit/test_retry_policy.py` | Fake clock; every domain; budget exhausted vs remaining; deadline. |
| `tests/unit/test_ports_contract.py` | Fakes implement Protocols (`@runtime_checkable` or `typing.cast` / explicit method presence). Structural test that production `src` has **no** subclass of OpenAI/SQLA. |
| `tests/unit/test_schemas_api.py` / auth tests | Still 401/404/409; messages still catalog (pin they match `CATALOG[code].public_message`). |

### 4.4 Do not create

`infrastructure/`, `api/routes/generations.py`, `application/structured_generation.py`, prompt modules, `failures` extra codes, Docker, migrations.

---

## 5. Scenario Matrix

### 5.1 Catalog completeness

| Scenario | Expected |
|---|---|
| `set(FailureCode)` | equals the 22 named §12 codes |
| Each code | unique http+domain+message; message len bounded (≤200), no `{exc}` interpolation |
| `INTERNAL_ERROR` message | `"An internal error occurred."` or equivalent constant; never `str(exc)` |

### 5.2 Classifier

| Input | Code |
|---|---|
| `SchemaNotFound` | `SCHEMA_NOT_FOUND` |
| `SchemaVersionDisabled` | `SCHEMA_VERSION_DISABLED` |
| `ProviderError(kind=rate_limit)` | `PROVIDER_RATE_LIMIT` |
| `ProviderError(kind=timeout)` | `PROVIDER_TIMEOUT` |
| `ProviderError(kind=unavailable)` | `PROVIDER_UNAVAILABLE` |
| `ProviderError(kind=auth)` | `PROVIDER_AUTH_ERROR` |
| `ProviderError(kind=bad_request)` | `PROVIDER_BAD_REQUEST` |
| `ProviderError(kind=refusal)` | `PROVIDER_REFUSAL` |
| `ProviderError(kind=content_policy)` | `CONTENT_POLICY_ERROR` |
| parse failure token | `JSON_PARSE_ERROR` |
| schema issues list | `SCHEMA_VALIDATION_ERROR` |
| business issues all repairable | `BUSINESS_VALIDATION_ERROR` + domain `validation_repair` |
| business issues all `repairable=False` | `BUSINESS_VALIDATION_ERROR` + domain `never` |
| `DeadlineExceeded` | `DEADLINE_EXCEEDED` |
| `PersistenceFailed` | `PERSISTENCE_ERROR` |
| `AuthFailed` / API flag | `AUTHENTICATION_FAILED` |
| `RuntimeError("timeout")` | `INTERNAL_ERROR` (not timeout) |
| exhausted wrapper `(VALIDATION_RETRY_EXHAUSTED, cause=SCHEMA_VALIDATION_ERROR)` | code exhausted, `cause_code` set |

### 5.3 RetryPolicy.decide

Use `now = t0`, `deadline = t0 + 60s`.

| Failure domain | Budget | Action |
|---|---|---|
| never (any code) | full | `stop` |
| stop (`DEADLINE_EXCEEDED`) | full | `stop` |
| provider_retry | calls 5, retries 2, time left | `provider_retry` |
| provider_retry | calls 0 | `stop` |
| provider_retry | retries 0 | `stop` |
| provider_retry | `now >= deadline` | `stop` |
| validation_repair | repairs 2, logical 3, time left | `validation_repair` |
| validation_repair | repairs 0 | `stop` |
| validation_repair | logical 1 (no new attempt) | `stop` |
| `PERSISTENCE_ERROR` | persist_retries 3 | `stop` (not provider/validation) |

### 5.4 Ports

| Scenario | Expected |
|---|---|
| Fake `LLMProvider` returns `ProviderSuccess` | type-checks; no SDK import |
| Fake repository methods exist | can be called in tests without DB |
| `Clock` fake returns frozen instants | used by retry-policy tests |
| grep `src/structured_output_gateway` | no `openai`, `sqlalchemy`, `opentelemetry` |

### 5.5 HTTP regression

| Scenario | Expected |
|---|---|
| GET `/v1/schemas` no auth | 401, message from catalog |
| unknown schema | 404 catalog message |
| disabled (injected registry) | 409 catalog message |
| POST `/v1/generations` | 404 |
| `/health/live` | 200 no auth |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class RetryDomain(enum.StrEnum):
    never = "never"
    provider_retry = "provider_retry"
    validation_repair = "validation_repair"
    stop = "stop"

class RetryAction(enum.StrEnum):
    stop = "stop"
    provider_retry = "provider_retry"
    validation_repair = "validation_repair"

@dataclass(frozen=True, slots=True)
class Failure:
    code: FailureCode
    layer: FailureLayer
    retry_domain: RetryDomain
    http_status: int
    public_message: str
    envelope_retryable: bool
    cause_code: FailureCode | None = None
    issues: tuple[ValidationIssue, ...] = ()
```

`LLMProvider` Protocol:

```python
class LLMProvider(Protocol):
    def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError: ...
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task.

### Task 1: Pre-flight

- [ ] `pytest -q` green on Phases 0–3.
- [ ] Restate: no generate endpoint, no SDK, no sleep.

### Task 2: Catalog + `Failure`

- [ ] Failing tests §5.1.
- [ ] Implement `domain/failures.py` catalog + `Failure.from_code(...)`.
- [ ] Green. Commit.

### Task 3: Classifier

- [ ] Failing tests §5.2 including anti-substring.
- [ ] Implement `FailureClassifier`.
- [ ] Green. Commit.

### Task 4: `RetryBudget` + `RetryPolicy.decide`

- [ ] Failing tests §5.3 with a fake `now`.
- [ ] Implement `domain/policies.py`.
- [ ] Green. Commit.

### Task 5: Ports + command type

- [ ] Protocols + `GenerationCommand`.
- [ ] Fakes in tests only (`tests/fakes/` or inline).
- [ ] Extend import-boundary to `ports/` and `application/`.
- [ ] Green. Commit.

### Task 6: Wire Phase 3 envelope to catalog

- [ ] Auth 401 + registry 404/409 use catalog messages/http/retryable.
- [ ] Existing API tests still pass (update message assertions if they pinned old copy).
- [ ] Green. Commit.

### Task 7: Gates

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Grep: no `openai`, `sqlalchemy`, `opentelemetry` under `src/`.
- [ ] No `api/routes/generations.py`. No `infrastructure/`.

### Task 8: Close-out

- [ ] Diff review: no unrelated refactors.
- [ ] `AGENTS.md`: Phase 4 complete when checklist passes; next Phase 5 Prompt Builder.
- [ ] Fill learning table in the PR.

---

## 8. Verification Checklist (§25.4)

- [ ] 22 named codes, each tested for domain + HTTP + envelope retryable.
- [ ] Classifier: typed mapping; unknown → `INTERNAL_ERROR` without leaking `str(exc)`.
- [ ] `timeout` in an auth error message does **not** become `PROVIDER_TIMEOUT`.
- [ ] Business all-non-repairable → `never`; any repairable → `validation_repair`.
- [ ] `decide` never sleeps; deadline and zero-budget → `stop`.
- [ ] Ports are Protocols; no production adapter.
- [ ] Phase 3 discovery/auth tests green.
- [ ] POST generate still 404.
- [ ] Domain/ports import-boundary clean.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why classify before retry? | Retry decisions must use stable typed meaning, not fragile exception text or transport-specific details. |
| Why two retry domains instead of one counter? | Provider retries repeat one logical attempt, while validation repair creates a new logical attempt and has separate cost and stopping bounds. |
| Why Protocols now if the adapter is Phase 6? | They lock dependency direction and let later adapters be tested against owned, provider-neutral contracts. |
| Why is `PERSISTENCE_ERROR` not a provider retry? | Database persistence has its own bounded retry policy; repeating LLM generation cannot repair an audit-write failure. |
| Simpler alternative rejected (`except Exception: retry`)? | It conflates permanent, policy, validation, and transient failures, causing unsafe or wasteful retries. |
| Future metric? (`structured_generation_failures_total{code=...}`) — **do not add metrics this phase** | Count failures by the bounded `FailureCode` catalog and alert on schema/version quality trends without content-bearing labels. |

---

## 10. Risks / Watch-outs

- **Phase 9/10 theft.** Sleep, jitter, repair prompts, no-progress hash are **not** this phase. `decide` is a boolean/enum, not a loop.
- **Phase 6 theft.** No SDK, no HTTPX client, no API key for the LLM.
- **Substring classification.** The anti-test in §5.2 is mandatory.
- **Leaky INTERNAL_ERROR.** If a test ever sees `"division by zero"` in the envelope, fail it.
- **Catalog vs Phase 3 copy.** After Task 6 there is one message per code.
- **`IDEMPOTENCY_CONFLICT`.** Not in §12; do not sneak it in.
- **Mutable budget.** Always return a new `RetryBudget`.

---

## 11. Explicitly Not Done When Phase 4 Ends

Not done because `enum` exists.

Not done if:

- any §12 code is missing or an extra code appeared;
- retry policy sleeps or calls a provider;
- `infrastructure/providers/primary_provider.py` exists;
- POST `/v1/generations` works;
- FastAPI leaked into `domain/` or `ports/`.

Stop at the phase boundary and request review.
