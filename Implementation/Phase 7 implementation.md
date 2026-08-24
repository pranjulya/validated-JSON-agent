# Phase 7 — Parse and Validation Pipeline: Implementation Plan

> **Document role:** Executable Phase 7 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Implemented (Grok, 2026-08-24).  
> **Source of truth:** `Implementation.md` §22 Phase 7, §8.4 `ResponseParser` / `SchemaValidator` / `BusinessValidator`, §8.7 strict parse + canonical dump, §10.3 validation chain, FR-007–009, ADR-010, A-01, §11 issue codes, §18.1 parser tests, §20, §25.  
> **Depends on:** Phase 1 `CanonicalModel.canonical_json`; Phase 2 business validators; Phase 3 `SchemaDefinition`; Phase 4 `ProviderSuccess`, `ParseFailed`, `SchemaInvalid`, `BusinessInvalid`, `FailureClassifier`. **Does not require Phase 5 prompts or Phase 6 SDK.** Tests use `ProviderSuccess` fakes.  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **one parse → Pydantic → business → canonical** function. No orchestrator loop, no HTTP generate, no provider calls.

For agentic workers: work this phase only. Do not scaffold Phase 8+ (no `StructuredGenerationService`, no repair loop, no POST `/v1/generations`). Steps use checkbox (`- [ ]`) syntax.

---

## 1. Outcome and Measurable Success Criteria

**Build:** a strict JSON parser, Pydantic validation against the **registered** model, the existing business-validator chain, and canonical serialization from the trusted instance only.

**Learn:** each layer answers a different question (object vs contract vs domain). Provider structured output is not trust.

**Success criteria (all demonstrable):**

1. `ResponseParser.parse(success: ProviderSuccess)` yields **exactly one JSON object** (`dict`) or `ParseFailed`. Arrays, scalars, `null` roots, code fences, prose wrappers, extra top-level values, truncated JSON, and `NaN`/`Infinity` all fail parse.
2. Prefer `success.payload` when it is a mapping; still round-trip it through JSON before Pydantic so non-JSON types cannot sneak in. If payload is `None`, parse `success.text`. Both missing → `ParseFailed`.
3. `SchemaValidator.validate(obj, model_type)` uses the registered Pydantic class (`extra="forbid"`, existing strictness). Failures become `SchemaInvalid` with ≤20 `ValidationIssue`s (path + machine code + bounded message). **Never** return the provider dict as success.
4. Business validation runs **only** after schema success (FR-009). Non-empty issues → `BusinessInvalid`. Empty → continue. `source_input` is passed through and remains unread in V1 validators (A-01).
5. Success type carries the model instance **and** `canonical_json` from `model.canonical_json()`. Tests prove canonical bytes come from the model, not from the provider payload (whitespace, key order, money scale).
6. Fake `ProviderSuccess` fixtures cover: valid first payload for all three V1 schemas; malformed JSON; schema-invalid (extra field, wrong type, missing required); business-invalid invoice arithmetic; security+low ticket. Invalid payloads never produce `PipelineSuccess`.
7. `ParseFailed` / `SchemaInvalid` / `BusinessInvalid` still classify via existing `FailureClassifier` to `JSON_PARSE_ERROR` / `SCHEMA_VALIDATION_ERROR` / `BUSINESS_VALIDATION_ERROR`. Parser messages have **no** stack traces and **no** raw source/PII dumps (`json.JSONDecodeError.doc` is not copied).
8. Domain still has no FastAPI / openai / SQLAlchemy / telemetry imports. Pipeline does not call `LLMProvider`.
9. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`. POST `/v1/generations` stays **404**.

---

## 2. In Scope / Out of Scope

**In scope**

- `domain/parsing.py` — `ResponseParser` + `ParseFailed` location/reason (extend the Phase 4 exception; do not add a new failure code).
- `domain/schema_validator.py` (or `domain/pipeline.py` if tiny — prefer **separate parser + validator** files if either exceeds ~150 lines; otherwise one `domain/pipeline.py` is acceptable).
- Application (or domain) `run_pipeline(success, definition, source_input) -> PipelineSuccess` that sequences parse → schema → business → canonical.
- `PipelineSuccess` frozen: `model: CanonicalModel`, `canonical_json: str`.
- Pydantic `ValidationError` → `ValidationIssue` mapping (privacy-safe messages).
- Unit tests with fake `ProviderSuccess` only.
- Cap schema issues at 20 (same as Phase 2), deterministic order (`path`, then `code`).

**Out of scope**

- Heuristic extraction from markdown/prose (ADR-010). No brace-matching, no first-`{`-to-last-`}` slice.
- Silent type coercion (`"35"` → age `35` is already forbidden by Phase 1 models; do not relax).
- Prompt builder → Phase 5 (may already exist; pipeline must not import it).
- OpenAI adapter → Phase 6 (may already exist; pipeline must not call it).
- Orchestrator, budgets, repair prompts, no-progress hash → Phase 8 / 10.
- Provider retries → Phase 9.
- POST `/v1/generations`, envelope for pipeline failures at HTTP → Phase 11 (classifier exists; do not add a generate route).
- New business issue codes or source-grounding.
- New third-party JSON libraries (`orjson`, `jsonschema` extra parser). Stdlib `json` + Pydantic only.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Parser input is `ProviderSuccess` only. `ProviderError` never enters the pipeline; the orchestrator (Phase 8) classifies it first. If tests pass an error, that is a TypeError. | §10.3 chain starts after a provider **response**. |
| D2 | Payload preference: if `payload is not None`, it must be a `Mapping`. Serialize with `json.dumps(payload, allow_nan=False, default=None forbidden)` — use `json.dumps(..., allow_nan=False)` and **no** `default=` hook; dump failure → `ParseFailed`. Then `json.loads` the string. Do not `model_validate(payload)` directly. | §8.7 revalidate through the application boundary; JSON-only types. |
| D3 | Text path: `success.text` must be `str`. `json.loads(text, parse_constant=_reject)` where `_reject` raises so `NaN`/`Infinity` fail. After loads, `isinstance(value, dict)` is required. `list` / `str` / `int` / `float` / `bool` / `None` → `ParseFailed`. | V1 schemas are objects. |
| D4 | Python `json.loads` of `{}\n{}` raises `JSONDecodeError` (extra data) — treat as `ParseFailed`. Code fences and prose fail the same way. **Do not** strip fences. Leading/trailing whitespace around a **single** object is valid JSON and **passes**. | ADR-010 vs JSON-spec whitespace. |
| D5 | `ParseFailed` gains `reason: str` (stable, ≤128 chars, no document snippet) and `position: int \| None` (from `JSONDecodeError.pos` when present). `str(ParseFailed)` is the reason. Classifier still maps type → `JSON_PARSE_ERROR` (ignore extra fields). | §13.4 bounded parse location, not stack/`doc`. |
| D6 | Empty content: `payload is None` and (`text is None` or `text.strip()==""`) → `ParseFailed(reason="empty_output")`. | Truncation/empty model. |
| D7 | `SchemaValidator` calls `model_type.model_validate(obj)` on the parsed dict. Catch `ValidationError` only. Other exceptions → let them fail tests / become `INTERNAL_ERROR` later; do not swallow. | Typed classification. |
| D8 | Each Pydantic error → `ValidationIssue(code=error["type"], path=_dot_path(error["loc"]), message=_safe_msg(error), repairable=True)`. `code` is Pydantic’s `type` string (`missing`, `extra_forbidden`, `int_type`, …). **Do not** add these to the §11 business allowlist. Schema vs business remain different `FailureCode`s. | §13.4 “machine codes”; avoid a second catalog ADR. |
| D9 | `_dot_path`: join `loc` with `.`; skip the root model name if Pydantic includes it; integer loc parts stay decimal (`line_items.0.line_total`). | Matches Phase 2 invoice paths. |
| D10 | `_safe_msg`: ≤256 chars (Phase 2 `MAX_MESSAGE_LENGTH`). **Do not** interpolate `error["input"]` or ctx values that are user/provider content. Use a fixed template: `"{path}: {type}"` plus constraint name when ctx has `max_length`/`gt`/`ge` as **numbers** only. | Privacy; pydantic msgs often echo input. |
| D11 | Schema issues: collect-all from `ValidationError.errors()`, sort by `(path, code)`, cap 20. All `repairable=True` in V1 (another model attempt can fix schema misses). Empty errors list must not happen; if it does, `ParseFailed` is wrong layer — raise `RuntimeError` (programmer). | A-10 cap. |
| D12 | Business: `definition.business_validator.validate(model, source_input)`. Reuse Phase 2 classes. Non-empty → `BusinessInvalid(issues)`. Do not re-run Pydantic. | FR-009. |
| D13 | `PipelineSuccess.canonical_json` is `model.canonical_json()` exactly (compact separators, `ensure_ascii=False`, money 2 dp). Tests: provider text with extra spaces still yields the Phase 1 canonical string for the spec example. | §8.7 never serialize the provider payload. |
| D14 | Pipeline return: **either** `PipelineSuccess` **or** raise `ParseFailed` / `SchemaInvalid` / `BusinessInvalid`. Do not invent a new Result monad. Callers (Phase 8) `except` those three and classify. | Matches Phase 4 classifier inputs. `SchemaInvalid`/`BusinessInvalid` stay dataclasses; **raise them as exceptions** by making them inherit `Exception` **or** return a union. **Lock: raise.** Change `SchemaInvalid` and `BusinessInvalid` to `Exception` subclasses (frozen dataclass exceptions). Update Phase 4 classifier tests if `isinstance` still works (it will). |
| D15 | `run_pipeline` lives in `application/pipeline.py` so domain parser/validator stay HTTP-free and orchestrator-free. It may import domain + `SchemaDefinition`. It must not import FastAPI or `openai`. | §20 `application/` is the use-case layer; Phase 8 will call this. |
| D16 | `refused=True` on `ProviderSuccess`: treat as programmer error (`ValueError`). Phase 6 adapter returns `ProviderError` for refusals; fakes should not mix layers. | Keep parse tests honest. |
| D17 | No logging. No telemetry. | Phase 14. |
| D18 | Do not extend `FailureCode`. Do not map pipeline outputs to HTTP this phase. | Phase 4 catalog is closed. |

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/parsing.py` | `ResponseParser`, JSON constant reject, empty/payload/text rules. |
| `src/structured_output_gateway/domain/schema_validator.py` | `SchemaValidator.validate` → model or raise `SchemaInvalid`. |
| `src/structured_output_gateway/application/pipeline.py` | `PipelineSuccess`, `run_pipeline`. |

### 4.2 Modified source

| File | Change |
|---|---|
| `domain/classifier.py` | `ParseFailed` may move to `parsing.py` (re-export from classifier **or** update imports). `SchemaInvalid` / `BusinessInvalid` become exceptions. Prefer: keep names importable from `classifier` as re-exports so Phase 4 tests need only exception-base change. |
| `tests/unit/test_classifier.py` | Still passes with exception subclasses. |
| `AGENTS.md` | Phase 7 in progress / complete; next Phase 8. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_parsing.py` | §5.1 rows. |
| `tests/unit/test_schema_validator.py` | Extra field, missing, wrong type, money number vs string. |
| `tests/unit/test_pipeline.py` | Full chain: 3 valid V1 examples; parse fail; schema fail; business fail; canonical ≠ provider whitespace; contradictory `source_input` still no-op for customer (A-01). |
| `tests/fixtures/` | Optional JSON strings for fence/prose/truncated; keep small. |

### 4.4 Do not create

`application/structured_generation.py`, generate route, repair policy loop, parser heuristics, `json5`, infrastructure imports in domain.

---

## 5. Scenario Matrix (every row is a test)

### 5.1 Parser

Use `ProviderSuccess(payload=..., text=..., usage=Usage(), provider_request_id=None, finish_reason="stop", refused=False)`.

| Scenario | Expected |
|---|---|
| `payload={"name":"A","email":"a@b.co","age":None}` | dict (payload path) |
| `payload=None`, `text='{"name":"A","email":"a@b.co","age":null}'` | dict |
| both set, payload valid, text **invalid** | **payload wins**; no `ParseFailed` |
| `payload=None`, `text=None` | `ParseFailed` `empty_output` |
| `text=""` / whitespace | `ParseFailed` |
| `text="[]"` / `text="1"` / `text='"x"'` / `text="true"` / `text="null"` | `ParseFailed` |
| `text="```json\\n{}\\n```"` | `ParseFailed` |
| `text="Here: {\\n}\\n"` | `ParseFailed` |
| `text="{}{}"` | `ParseFailed` |
| `text='{"a": NaN}'` or Infinity | `ParseFailed` |
| truncated `'{"name":'` | `ParseFailed`; reason has no full document |
| `text="  {\\n  \\"a\\": 1\\n}  "` | **ok** (whitespace) |
| `payload` contains a `datetime` | `ParseFailed` (dump fail) |
| `refused=True` | `ValueError` before parse |

### 5.2 Schema validator

| Scenario | Expected |
|---|---|
| Spec example dict for each V1 model | instance of that model |
| extra key on customer | `SchemaInvalid`; path `unexpected`/`extra_forbidden`; repairable True |
| missing `email` | path `email`; code `missing` |
| `"age": "35"` | type error; does not coerce |
| invoice money as JSON number `100` | schema fail (string required) |
| `security` + `low` ticket dict | **schema success** (business later) |

### 5.3 Pipeline

| Scenario | Expected |
|---|---|
| Customer spec example as text | `PipelineSuccess`; canonical matches Phase 1 dump |
| Invoice spec example | success; money `"100.00"` in canonical even if provider text had pretty-print |
| Support spec example | success |
| Invoice with wrong `total` (schema-valid) | `BusinessInvalid` with `INVOICE_TOTAL_MISMATCH`; no `PipelineSuccess` |
| Support `security`+`low` | `BusinessInvalid` `SECURITY_TICKET_PRIORITY_TOO_LOW` |
| Customer valid model + `source_input` that denies the email | still success (A-01) |
| Malformed text | `ParseFailed`; classifier → `JSON_PARSE_ERROR` |
| Extra field | `SchemaInvalid`; classifier → `SCHEMA_VALIDATION_ERROR` with issues |
| Canonical: provider text key order different | canonical key order from model dump, not provider |
| Issue messages for schema fail with PII in a field value | message does not contain that PII |

### 5.4 Anti-regression

| Scenario | Expected |
|---|---|
| Phase 1–4 tests | green |
| Business validator tests | unchanged |
| Domain import scan | no FastAPI/openai |
| POST `/v1/generations` | 404 |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class ParseFailed(Exception):
    def __init__(self, reason: str, position: int | None = None) -> None:
        self.reason = reason
        self.position = position
        super().__init__(reason)

@dataclass(frozen=True, slots=True)
class SchemaInvalid(Exception):
    issues: tuple[ValidationIssue, ...] = ()

@dataclass(frozen=True, slots=True)
class BusinessInvalid(Exception):
    issues: tuple[ValidationIssue, ...]

@dataclass(frozen=True, slots=True)
class PipelineSuccess:
    model: CanonicalModel
    canonical_json: str

def run_pipeline(
    success: ProviderSuccess,
    definition: SchemaDefinition,
    source_input: str,
) -> PipelineSuccess:
    obj = ResponseParser.parse(success)
    model = SchemaValidator.validate(obj, definition.model_type)
    issues = definition.business_validator.validate(model, source_input)
    if issues:
        raise BusinessInvalid(issues)
    return PipelineSuccess(model=model, canonical_json=model.canonical_json())
```

---

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task.

### Task 1: Pre-flight

- [ ] `pytest -q` green.
- [ ] Restate: no generate HTTP, no adapter calls, no repair loop.

### Task 2: Parser

- [ ] Failing tests §5.1.
- [ ] `domain/parsing.py`; extend `ParseFailed`.
- [ ] Re-export so classifier tests still import it.
- [ ] Green. Commit.

### Task 3: Schema validator

- [ ] Failing tests §5.2.
- [ ] `SchemaInvalid` as exception; safe issue mapping; cap 20.
- [ ] Green. Commit.

### Task 4: Pipeline

- [ ] Failing tests §5.3.
- [ ] `run_pipeline` + `PipelineSuccess`.
- [ ] Classifier still maps the three types.
- [ ] Green. Commit.

### Task 5: Gates

- [ ] `ruff check src tests && ruff format --check src tests && mypy && pytest`
- [ ] Grep: no fence-stripping helpers; no `json.JSONDecodeError.doc` in messages.
- [ ] No generate route.

### Task 6: Close-out

- [ ] Diff review.
- [ ] `AGENTS.md`: Phase 7 complete; next Phase 8 Orchestrator Happy Path.
- [ ] Fill §9.

---

## 8. Verification Checklist (§25.4)

- [ ] One JSON object only; fences/prose/arrays/scalars/NaN fail.
- [ ] Payload preferred and JSON-round-tripped.
- [ ] Extra fields and wrong types never yield `PipelineSuccess`.
- [ ] Business layer not reached on schema failure (spy or issue-code absence).
- [ ] Business failures do not produce canonical success.
- [ ] Canonical string matches `CanonicalModel.canonical_json()`.
- [ ] Parse/schema messages have no stack, no `doc`, no fixture PII.
- [ ] Classifier codes unchanged.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why parse if the vendor already returned structured JSON? | Provider structured output is a generation constraint, not trust. The parser still demands exactly one JSON object. |
| Why JSON-round-trip `payload` instead of `model_validate(payload)`? | SDK objects can carry non-JSON types. Round-trip through `json` makes the application boundary JSON-only. |
| Why is a code fence a parse failure, not “helpful extraction”? | ADR-010: no heuristic extraction. If we strip fences, we silently accept non-JSON envelopes. |
| Why are schema issue codes Pydantic `type` strings, not new §11 codes? | §11 is the business allowlist. Schema failures already have `FailureCode.SCHEMA_VALIDATION_ERROR`; field codes stay Pydantic’s `type`. |
| Why canonical from the model, not `json.dumps(provider_dict)`? | Money scale, key order, and nulls must come from the trusted instance (§8.7). |
| Simpler alternative rejected (one `model_validate_json(text)` call)? | That collapses parse vs schema vs business, so repair prompts cannot be reason-aware. |
| Future metric? (`structured_generation_validation_failures_total{layer=...}`) — **do not add this phase** | Count parse/schema/business failures in Phase 14 without content labels. |

---

## 10. Risks / Watch-outs

- **Heuristic creep.** If a test is greened by stripping ` ```json `, stop and revert.
- **Pydantic messages leaking input.** Mandatory PII test.
- **Making `SchemaInvalid` a non-exception union** and then inventing a Result type the classifier does not understand.
- **Calling business validators on schema-invalid dicts.**
- **Phase 8 theft.** No attempt counters, no repair, no provider port.
- **Import cycle:** `classifier` ↔ `parsing`. Prefer `ParseFailed` in `parsing.py` and classifier importing it; keep re-exports stable.

---

## 11. Explicitly Not Done When Phase 7 Ends

Not done if:

- any invalid fixture returns `PipelineSuccess`;
- fences are stripped;
- canonical JSON is the provider’s pretty-print;
- generate HTTP works;
- the pipeline imports the OpenAI SDK.

Stop at the phase boundary and request review.
