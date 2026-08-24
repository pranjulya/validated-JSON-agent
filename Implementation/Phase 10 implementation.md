# Phase 10 — Validation Repair: Implementation Plan

> **Document role:** Executable Phase 10 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phases 8–9 are complete** (Grok, 2026-08-24).  
> **Source of truth:** `Implementation.md` §22 Phase 10, §8.5 items 6–8, §8.6 `REPAIRING` → `GENERATING`, §10.3, §12 `JSON_PARSE_ERROR` / `SCHEMA_VALIDATION_ERROR` / `BUSINESS_VALIDATION_ERROR` / `VALIDATION_RETRY_EXHAUSTED`, §13.1–13.2 / §13.4–13.5, A-07 / A-10, FR-011 / FR-012 / FR-014, §18.2 #2–5, §19 repair / no-progress rows.  
> **Depends on:** Phase 4 `RetryPolicy` / `RetryBudget` / `Failure` / issues; Phase 5 `PromptBuilder.repair`; Phase 7 pipeline; Phase 8 orchestrator; Phase 9 resilient provider (call counts + deadline).  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **reason-aware repair of output failures**. Provider sleep/jitter stays in Phase 9. POST `/v1/generations` is Phase 11.

For agentic workers: work this phase only. Do not add the generate HTTP route, OpenAPI, rate limits, SQLAlchemy, no-progress codes outside §12, or a second prompt builder. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If Phase 8 `StructuredGenerationService` or Phase 9 wrapper is missing, **stop**. Do not reimplement provider retry inside the repair loop.

---

## 1. Outcome and Measurable Success Criteria

**Build:** the orchestrator **validation-repair loop**: at most **two** repairs after the initial logical attempt (max **3** logical attempts), reason-aware `PromptBuilder.repair`, A-10 no-progress hash, 8 KiB prior-output cap.

**Learn:** corrective prompting, bounded cost, retry-domain separation. A parse miss is not a timeout. A timeout is not a repair.

**Success criteria (all demonstrable):**

1. Parse-invalid → repair → valid: `logical_attempts=2`, `validation_retries=1`, `repaired=true`, `provider_retries=0` unless Phase 9 also retried transients.
2. Schema-invalid → repair → valid: same counter shape; repair prompt includes safe field paths and machine codes, not stack traces.
3. Repairable business-invalid → repair → valid: invoice arithmetic and security-priority fixtures; issue codes in the repair call match Phase 2 allowlist.
4. Identical invalid output (same A-10 signature) on the next logical attempt **stops even if** repairs remain. Terminal `VALIDATION_RETRY_EXHAUSTED` with `cause_code` of the repeated concrete failure. No third provider logical attempt.
5. Total **inner** provider calls never exceed the remaining call budget (default cap **5**). Deadline or `provider_calls_remaining==0` stops even if `validation_repairs_remaining > 0`.
6. Non-repairable paths never call `PromptBuilder.repair`: refusal, policy, provider auth, unknown/disabled schema, `PERSISTENCE_ERROR`, business issues with **all** `repairable=False`.
7. Prior output in the repair prompt is ≤ **8192** UTF-8 bytes (default; configured cap). Truncation is deterministic. The no-progress hash uses the **uncapped** canonical JSON / parse payload, not the truncated prompt fragment.
8. POST `/v1/generations` remains **404**.
9. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- Extend `StructuredGenerationService` to execute `RetryAction.validation_repair` (Phase 8 only recorded `decide`).
- Pure no-progress signature helper (domain).
- 8 KiB (configurable) prior-output bound applied **before** `PromptBuilder.repair`.
- Repair issue list capped at **20**, same deterministic order as Phase 2 (path then code).
- Attempt rows: `VALIDATION_REPAIR` for logical attempts after the first.
- Tests for §18.2 #2–5 and the no-progress / budget / non-repairable rows below.
- `FakePromptBuilder.repair` recording (Phase 8 already forbids it; Phase 10 requires it).

**Out of scope**

- `PromptBuilder` templates / injection delimiter design → **Phase 5**. This phase **calls** `repair(...)`; it does not invent a second builder or system-prompt assembler.
- Provider jitter / `Retry-After` / cancellation implementation → **Phase 9** (already required). New logical attempts go **through** the wrapper; the wrapper streak resets because it is a new `generate` invocation.
- POST `/v1/generations`, OpenAPI, rate/concurrency/payload HTTP limits → **Phase 11**.
- PostgreSQL → **Phase 12**.
- Idempotency → **Phase 13**.
- New `FailureCode` (`NO_PROGRESS`, `CANCELLED`, `IDEMPOTENCY_CONFLICT`).
- Source-grounding repair text (A-01).
- Changing max repairs (2), max logical attempts (3), max calls (5), or 60s deadline (ADR).

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Repair is an orchestrator loop, not a wrapper around `LLMProvider`. Each repair is a **new logical attempt** with new messages from `PromptBuilder.repair`. | §13.1. |
| D2 | Max **2** validation repairs, max **3** logical attempts. `RetryBudget.validation_repairs_remaining` starts at 2; `logical_attempts_remaining` starts at 3. After a successful initial attempt, repairs stay 0 used. | §13.2 / FR-012. |
| D3 | Only these classified codes may repair: `JSON_PARSE_ERROR`, `SCHEMA_VALIDATION_ERROR`, `BUSINESS_VALIDATION_ERROR` whose `retry_domain == validation_repair` (any issue `repairable=True` — Phase 4 D7). | FR-011 / §13.4. |
| D4 | `RetryPolicy.decide` remains the oracle. Orchestrator executes `validation_repair` only when `decide` returns that action **and** no-progress has not fired. | §8.3 / Phase 8 D8. |
| D5 | After a repairable failure: persist the failed attempt, compute signature, if signature **equals** the previous logical attempt's signature → stop (`VALIDATION_RETRY_EXHAUSTED`, `cause_code` = concrete code) **without** another provider call. Else `PromptBuilder.repair`, then resilient `generate`, then pipeline. | A-10 / §18.2 #5. |
| D6 | No-progress signature = SHA-256 hex of `payload_bytes + 0x1F + ",".join(sorted(unique issue codes))`. `payload_bytes`: if JSON parsed (schema or business fail), **canonical JSON UTF-8** of the parsed object / trusted-but-invalid model dump (business: `CanonicalModel.canonical_json()`). If parse failed, UTF-8 bytes of the **raw parse payload** the parser saw (not raw SDK/error text beyond that). **Do not** hash raw provider prose when a parsed object exists. | A-10. |
| D7 | Issue-code set: `tuple(sorted({i.code for i in failure.issues}))`. If empty (typical parse), use `(failure.code,)` e.g. `("JSON_PARSE_ERROR",)`. Codes are catalog/issue enums' **values**, stable strings. | A-10 “sorted unique issue-code set”. |
| D8 | Hash input is **not** truncated. Prompt prior-output **is** truncated. Truncation must not create false progress. | Split A-10 vs 8 KiB cap. |
| D9 | Prior-output cap: default **8192** UTF-8 bytes; Settings `repair_prior_output_max_bytes` with hard upper bound **< 100 KiB** (input limit). Truncate to whole UTF-8 characters (drop a trailing incomplete sequence). Do not append `"..."`. | A-10 / §13.2. |
| D10 | Repair issues passed to the prompt builder: at most **20**, order path then code (Phase 2). Messages bounded 256 chars already. Paths + codes only plus those bounded messages — **no** source text, **no** stack traces, **no** provider bodies. | §13.2 / §14.3. |
| D11 | `PromptBuilder.repair(command, schema, prior_output: str, issues, attempt: int)` is Phase 5's port. `attempt` is the **next** logical attempt number (2 or 3). Orchestrator does not concatenate schema JSON itself. | FR-005. |
| D12 | Repair prompt must ask for the **complete** object, not a JSON patch. That contract lives in Phase 5 templates; Phase 10 tests assert `repair` was called with the capped prior output and issues, and that `initial` is not reused as the second messages. | §13.4. |
| D13 | New logical attempt uses a **new** `ProviderRequest` (new messages, same `provider_schema`, temperature 0, same deadline). Phase 9 wrapper sees a fresh streak. | Provider retries vs repairs. |
| D14 | Counters: `logical_attempts` = pipeline runs that produced success or a classified output failure (not provider-only inner retries). `validation_retries` = executed repairs (0–2). `repaired` = success **and** `validation_retries >= 1`. `provider_calls` / `provider_retries` remain **inner** Phase 9 totals across the whole request. | §14.2. |
| D15 | Exhaustion after using the repair budget: `VALIDATION_RETRY_EXHAUSTED` + `cause_code` last concrete parse/schema/business code. Public `details` still come from the **last** issue list (cap 20) — Phase 11 maps them; Phase 10 must **keep** `failure.issues` on the exhausted wrapper. | §12 / §14.3. |
| D16 | If `decide` returns `stop` because deadline/call budget is gone **during** a repairable failure: terminal `DEADLINE_EXCEEDED` or `PROVIDER_RETRY_EXHAUSTED` as Phase 9/policy already classify — **do not** relabel as validation exhaustion. Earliest exhausted bound wins (§13.2). | FR-014. |
| D17 | Do not repair after `PROVIDER_REFUSAL`, `CONTENT_POLICY_ERROR`, provider never-retry codes, persist errors. Test each. | §13.4. |
| D18 | Business all-non-repairable: domain `never` (Phase 4 D7) → no `repair` call. V1 shipped issues are all repairable; tests inject a fake `repairable=False` issue. | §13.4. |
| D19 | No `while invalid`. Bounded `for` / remaining-budget loop. No recursion. | §13.5. |
| D20 | `FakePromptBuilder.repair` must **not** receive `command.input` duplicated as if it were trusted instructions — the builder owns delimiting. Orchestrator passes `command` through. Tests with PII in `input` still assert repository/telemetry have no PII; repair-call recording in unit tests may include the capped prior **model** JSON (not the customer source) as the `prior_output` argument. | FR-018. |
| D21 | Parse-location in issues: Phase 7 supplies a bounded path/message. Phase 10 does not parse stack traces out of exceptions. | §13.4. |
| D22 | Do not add hash salt/key. SHA-256 of the specified material is enough; this is not a password. | A-10. |

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/repair.py` | `no_progress_signature(...)`, `truncate_prior_output(text, max_bytes)`, maybe `RepairMaterial` frozen blob. Pure. No FastAPI/SDK. |

### 4.2 Modified

| File | Change |
|---|---|
| `application/structured_generation.py` | Execute validation-repair loop; signature memory; cap prior output; increment counters; persist `VALIDATION_REPAIR` attempts. |
| `config.py` | Optional `repair_prior_output_max_bytes: int = 8192` with `ge=1` and `le=65535` (or any bound **< 102400**). |
| `application/results.py` | No new public fields. `repaired` already on metadata. |
| `tests/fakes/prompts.py` | Record `repair` calls. |
| `tests/fakes/provider.py` | Queue multiple payloads (invalid then valid). |
| `AGENTS.md` | When **implementing**: Phase 10 complete; next Phase 11. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_repair_signature.py` | Hash stability; parse vs canonical JSON; code-set sort; truncation does not change hash; PII in source does not enter signature if not in parsed object. |
| `tests/unit/test_structured_generation.py` | §5 scenarios (extend Phase 8/9 file or split `test_structured_generation_repair.py`). |

### 4.4 Do not create

`api/routes/generations.py`, extra `FailureCode`s, a new `PromptBuilder` class, OpenAI client, Alembic.

---

## 5. Scenario Matrix

Phase 8 success and Phase 9 timeout-then-success must stay green.

### 5.1 Repair then success (§18.2 #2–4)

| Inner logical payloads | Terminal | `logical_attempts` | `validation_retries` | `repaired` | `repair()` calls |
|---|---|---:|---:|---|---:|
| malformed JSON, then valid customer | `GenerationResult` | 2 | 1 | true | 1 |
| schema-invalid (extra field / missing required), then valid invoice | `GenerationResult` | 2 | 1 | true | 1 |
| business-invalid invoice totals, then valid | `GenerationResult` | 2 | 1 | true | 1 |
| security + `low`, then `high` | `GenerationResult` | 2 | 1 | true | 1 |
| malformed, malformed, valid | `GenerationResult` | 3 | 2 | true | 2 |

`provider_calls` ≥ `logical_attempts`. If Phase 9 does not extra-retry, they are equal.

### 5.2 Exhaustion and no-progress (§18.2 #5)

| Inner payloads | `repair()` | Provider logical gens | Terminal | cause_code |
|---|---:|---:|---|---|
| schema-invalid × 3 (all **different** signatures) | 2 | 3 | `VALIDATION_RETRY_EXHAUSTED` | `SCHEMA_VALIDATION_ERROR` |
| schema-invalid × 2 **identical** canonical JSON + codes | 1 | 2 | `VALIDATION_RETRY_EXHAUSTED` | `SCHEMA_VALIDATION_ERROR` |
| parse fail identical raw payload twice | 1 | 2 | `VALIDATION_RETRY_EXHAUSTED` | `JSON_PARSE_ERROR` |
| business mismatch identical twice | 1 | 2 | `VALIDATION_RETRY_EXHAUSTED` | `BUSINESS_VALIDATION_ERROR` |

Identical case: **no** third `generate`. `validation_retries=1` (one repair was attempted; the repeat stopped the next).

### 5.3 Shared budgets

| Setup | Expected |
|---|---|
| `provider_calls_remaining=1`, first output invalid | one call, no repair generate, `PROVIDER_RETRY_EXHAUSTED` or stop from `decide` (call budget) — **not** a silent skip. Prefer: classify output failure, `decide` sees 0 calls left → `stop`. Terminal is the **concrete validation code** if policy stops for call budget on a validation domain? **Lock:** Phase 4 D10: validation_repair with `provider_calls_remaining==0` → `stop`. Terminal `VALIDATION_RETRY_EXHAUSTED` is **wrong** (no repair ran). Keep concrete `SCHEMA_*` / parse / business code. |
| `now >= deadline` after first invalid | `DEADLINE_EXCEEDED`, no repair call |
| timeout (Phase 9) then invalid JSON then valid | provider retries **plus** one repair; total inner calls ≤ 5 |

### 5.4 Must not repair

| First outcome | `repair()` | Second generate |
|---|---:|---:|
| `PROVIDER_REFUSAL` | 0 | 0 |
| `CONTENT_POLICY_ERROR` | 0 | 0 |
| `PROVIDER_AUTH_ERROR` | 0 | 0 |
| unknown schema (0 provider) | 0 | 0 |
| all issues `repairable=False` | 0 | 0 |
| `PERSISTENCE_ERROR` on RECEIVED | 0 | 0 |

### 5.5 Prompt material

| Check | Expected |
|---|---|
| prior output 9 KiB canonical JSON | `repair(..., prior_output)` length ≤ 8192 bytes UTF-8 |
| issues > 20 | 20 passed, path-then-code order |
| parse failure | no traceback substring in recorded issues |
| `initial` vs `repair` | second attempt messages come from `repair`, not a second `initial` |

### 5.6 Privacy / layering

| Check | Expected |
|---|---|
| repository events | no `command.input`, no emails |
| signature tests | two models that differ only in untrusted source text (same canonical JSON + codes) share a signature |
| orchestrator | no schema-name branches; no `hashlib` copy-paste in the HTTP layer (there is no HTTP yet) |

### 5.7 HTTP regression

POST `/v1/generations` → 404.

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
def no_progress_signature(*, payload: bytes, issue_codes: tuple[str, ...]) -> str:
    codes = ",".join(sorted(set(issue_codes)))
    return hashlib.sha256(payload + b"\x1f" + codes.encode("utf-8")).hexdigest()


def truncate_prior_output(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    return raw[:max_bytes].decode("utf-8", errors="ignore")
```

Loop (conceptual):

```text
prev_sig = None
loop logical attempts 1..3:
    messages = initial if attempt==1 else repair(...)
    resilient.generate(...)          # Phase 9
    pipeline.run(...)
    if trusted: complete_success; return Result(repaired=attempt>1)
    failure = classify(...)
    action = decide(failure, budget, now)
    sig = no_progress_signature(...)
    if action != validation_repair: persist; return failure or exhausted
    if sig == prev_sig: return VALIDATION_RETRY_EXHAUSTED(cause=failure.code, issues=...)
    prev_sig = sig
    persist failed attempt
    decrement repair + logical budget
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task. **Do not start if Phases 8–9 are incomplete.**

### Task 1: Pre-flight

- [ ] Phase 8–9 tests green.
- [ ] Restate: no generate route, no new failure codes, no second prompt builder.

### Task 2: Signature + truncate helpers

- [ ] Failing tests §5.6 hash rows.
- [ ] `domain/repair.py`.
- [ ] Green. Commit.

### Task 3: One repair then success (parse)

- [ ] Customer malformed → valid.
- [ ] Counters and `repair()` once.
- [ ] Green. Commit.

### Task 4: Schema + business repair

- [ ] Invoice extra-field / totals; support security+low.
- [ ] Green. Commit.

### Task 5: Two repairs + exhaustion

- [ ] Three distinct invalids → exhausted.
- [ ] Green. Commit.

### Task 6: No-progress

- [ ] Identical signature stops without a third generate.
- [ ] Green. Commit.

### Task 7: Budgets, deadline, non-repairable

- [ ] §5.3–5.4.
- [ ] Green. Commit.

### Task 8: 8 KiB cap + issue cap + privacy

- [ ] §5.5–5.6.
- [ ] Green. Commit.

### Task 9: Gates + close-out

- [ ] `ruff` / `mypy` / `pytest`
- [ ] POST generate still 404.
- [ ] Fill learning table.
- [ ] `AGENTS.md`: Phase 10 complete; next Phase 11 Generation API.

---

## 8. Verification Checklist

- [ ] Parse / schema / business each repair to success with `repaired=true`.
- [ ] Max two repairs; third distinct invalid → `VALIDATION_RETRY_EXHAUSTED` + `cause_code` + last issues.
- [ ] Repeated signature stops early; call count proves it.
- [ ] Refusal/policy/auth/disabled: `repair()` never called.
- [ ] Call budget and deadline beat remaining repair counts.
- [ ] Prior output ≤ 8192 bytes in `repair()` args; hash uncapped.
- [ ] ≤20 issues, path-then-code.
- [ ] No schema `if/elif` in the orchestrator.
- [ ] No raw source in repository events.
- [ ] POST `/v1/generations` 404.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why is repair a new logical attempt instead of “fix the JSON in process”? | |
| Why hash canonical JSON + issue codes, not raw provider text? | |
| Why stop on repeated signature while retries remain? | |
| Why not repair refusals? | |
| Simpler alternative rejected (`while not valid: call_llm()`)? | |
| Worst-case amplification after this phase? (5 calls, 3 logical, 2 provider retries/streak, 60s) | |

---

## 10. Risks / Watch-outs

- **Phase 9 double loop.** Do not retry transients in the repair `for` loop; the wrapper already does.
- **Phase 11 theft.** No route, no envelope `details` JSON — but **keep** issues on `Failure` so Phase 11 can map them.
- **False progress from truncation.** Hash uncapped material.
- **Exhausted vs concrete.** Do not emit `VALIDATION_RETRY_EXHAUSTED` when no repair ran (call budget / deadline / non-repairable).
- **PII in repair prompts.** Tests must not log recorded `prior_output` in pytest stdout; fixtures can use non-PII JSON.
- **New codes.** `NO_PROGRESS` is not in §12.
- **Phase 5 missing.** If `PromptBuilder.repair` does not exist, **stop** — do not inline templates here.

---

## 11. Explicitly Not Done When Phase 10 Ends

Not done because one invoice repaired in a unit test.

Not done if:

- identical invalid output is sent to the provider a third time;
- `while invalid` exists;
- POST `/v1/generations` works;
- refusals are repaired;
- trusted data is returned without `complete_success`;
- a new failure code appeared.

Stop at the phase boundary and request review. Next: **Phase 11 — Generation API** (`Implementation/Phase 11 implementation.md`).
