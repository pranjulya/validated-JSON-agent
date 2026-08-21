# Phase 1 — Schema Contracts: Implementation Plan

> **Document role:** Executable Phase 1 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement (Muse plan + Grok review, 2026-08-22).  
> **Source of truth:** `Implementation.md` §22 Phase 1, §4 (schemas), §8.7 (parsing/serialization), §9.2 (invariants), §18 (testing), §20 (layout), §25 (agent rules). Section 1.1 amendments override earlier sentences.  
> **Authorship:** Drafted by Muse; reviewed and completed by Grok (2026-08-22). Locked decisions in §3 supersede conflicting lines in the Muse draft and the 2026-08-21 Phase 1 expansion where they disagreed.

For agentic workers: work this phase only. Do not scaffold Phase 2+. Steps use checkbox (`- [ ]`) syntax for tracking.

---

## 1. Outcome and Measurable Success Criteria

**Build:** the three V1 Pydantic schemas (`customer_profile:v1`, `invoice_extraction:v1`, `support_ticket:v1`), canonical serialization, public JSON Schema snapshots, examples, unit tests, and bounded property tests.

**Learn:** strict types, `Decimal`, dates, enums, nested validation, public-schema snapshots.

**Success criteria (all must be demonstrable):**

1. Every field constraint in `Implementation.md` §4.1–4.3 is implemented exactly and enforced by a test at its boundary.
2. Extra fields are forbidden on every model (top level and nested line items).
3. Successful serialization is canonical: produced from the validated Pydantic instance only, deterministic, with `date` as `YYYY-MM-DD`, money as 2-dp decimal **strings**, and quantity as a plain decimal **string**.
4. Public application JSON Schema for each model is generated from the model (`model_json_schema()`), snapshotted in `tests/golden/schemas/`, and a test proves generated == snapshot (`Implementation.md` §18.6).
5. Schema-valid-but-business-invalid inputs (invoice arithmetic mismatch, `security` ticket with `low` priority) **pass** schema validation in Phase 1 — proving layering and that no Phase 2 logic leaks in.
6. No source-grounding issue codes, no business validators, no registry, no endpoints, no provider code.
7. Domain package does not import FastAPI, provider SDKs, SQLAlchemy, or telemetry SDKs.
8. Gates green locally and in CI: `ruff check src tests`, `ruff format --check src tests`, `mypy` (strict), `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- `src/structured_output_gateway/domain/` — shared base model, decimal-string annotations, the three schema modules, name/version constants.
- Canonical serialization on the shared base model.
- Golden public JSON Schema snapshot files + snapshot test.
- Valid example fixtures per schema (spec examples + boundary cases).
- Unit tests, boundary tables (`pytest.mark.parametrize`), bounded Hypothesis property tests, round-trip tests.
- `pyproject.toml`:
  - runtime: `email-validator` (required by Pydantic `EmailStr`);
  - dev: `hypothesis>=6,<7` (justified: §22 asks for property tests; keep strategies small).
- `AGENTS.md`: update the current-phase note to Phase 1.

**Out of scope (do NOT scaffold)**

- Business validators / arithmetic checks (`INVOICE_*_MISMATCH`, `SECURITY_TICKET_PRIORITY_TOO_LOW`) → Phase 2.
- Registry, lifecycle, `latest_version`, discovery endpoints → Phase 3.
- Provider-safe projection (`SchemaProjector`) → Phase 3/6. Only the **public** JSON Schema is snapshotted now.
- Prompt builder, provider adapter, parser, orchestrator, persistence, API routes, auth, metrics.
- New settings in `config.py`, changes to `main.py` / `api/` / CI workflow.
- Ten golden **source-text** examples per schema → Phase 17. Phase 1 examples are schema-valid JSON fixtures.
- ADRs — no approved decision changes. **Exception:** if the spike (Task 2) shows Pydantic cannot express a §4 contract faithfully, STOP and propose an ADR per §25.1.5 instead of silently deviating.

---

## 3. Locked Design Decisions

These are the Phase 1 contracts. Grok review (2026-08-22) resolved Muse vs `Implementation.md` disagreements here.

| # | Decision | Rationale |
|---|---|---|
| D1 | Shared base `CanonicalModel(BaseModel)` in `domain/types.py` with `model_config = ConfigDict(extra="forbid")` and a `canonical_json()` method. | §9.2 every model forbids extra fields; §8.7 serialize from the validated instance; §20 already names `domain/types.py`. Not a registry. |
| D2 | Money/quantity fields typed `Decimal` in memory. Input must be a **decimal string**: a before-validator requires `str` matching a plain-decimal pattern, then converts losslessly to `Decimal`. JSON numbers (int/float/bool), `NaN`, `Infinity`, exponents (`1e2`), signs (`+5.00`), and negatives are rejected. | §4.2 "decimal string"; §25.3 `Decimal` for invoice money; §8.7 no silent coercion. |
| D3 | **Money canonical form is exactly 2 fractional digits.** Validate “at most 2 dp” (`"200"`, `"200.0"`, `"200.00"` all accept). Serialize with `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)` then `format(..., "f")` so `"200"` becomes `"200.00"`. | §4.2 examples are 2 dp; Phase 10/13 hashes need one form per value. `ROUND_HALF_UP` matches the Phase 2 rounding lock. |
| D4 | **Quantity canonical form preserves validated scale** via `format(d, "f")` (`"2"` stays `"2"`, `"2.5"` stays `"2.5"`). Validate “at most 3 dp” and **`Decimal` value `> 0`** — reject `"0"`, `"0.0"`, `"0.000"`. Do not pad to `"2.000"`. | §4.2 example quantity is `"2"`; `> 0` is a value rule, not a string-equality rule. |
| D5 | Public JSON Schema for money/quantity is forced to `{"type": "string", "pattern": ...}` via `WithJsonSchema`. Quantity `> 0` is **Python-only** (the string pattern cannot express it). Snapshots + tests lock this. | Pydantic’s default Decimal schema is number-flavored; public schema must tell the truth about the wire type. |
| D6 | Strictness is **per-field**, not `ConfigDict(strict=True)`. Strict `int` for `age` (rejects `"35"`, floats, bools). `date` stays lax so ISO `YYYY-MM-DD` strings work. | §8.7 “strict types wherever provider behavior permits”. Full-model strict rejects ISO date strings and would break the provider path. |
| D7 | Trim **only** where §4 says “Trimmed”: `name`, `invoice_number`, line-item `description`, ticket `title` / `description`. Length is checked **after** trim. `email` and `currency` are not trimmed by our constraints. Email whitespace behavior is whatever `EmailStr` actually does — **pin it in the spike, do not invent a stricter email RFC.** | Literal §4.1–4.3. Model-wide `str_strip_whitespace` is rejected because it would trim currency too. |
| D8 | Enums via `enum.StrEnum` (`TicketCategory`, `TicketPriority`). | §22 learning goal; JSON Schema emits the value enum. |
| D9 | `email`: `EmailStr` + max 320 characters **after** `EmailStr` normalization. Add runtime dependency `email-validator`. Invalid-syntax examples in tests must match real `EmailStr` behavior (`a@b` is often valid; do not pre-commit to rejecting it). | `EmailStr` has no max length; 320 is ours. |
| D10 | Canonical JSON: `json.dumps(model_dump(mode="json"), separators=(",", ":"), ensure_ascii=False)` — UTF-8, compact, **field-declaration order, no `sort_keys`**. Deterministic on Python 3.12. | Matches §4 / §14.2 example key order. `sort_keys` would reorder invoice fields away from the public examples. One helper only (not a separate hash form). |
| D11 | Snapshots: committed golden files + `GOLDEN_UPDATE=1` env-gated regeneration in the test. No auto-update. CI must not set `GOLDEN_UPDATE`. | §9.2 / §18.6. Explicit regeneration prevents accidental contract drift. |
| D12 | Explicit titles/descriptions on each model so the public schema is self-describing. | §14.5 discovery later returns title and description. |
| D13 | Colocate `SCHEMA_NAME` and `SCHEMA_VERSION = "1"` on each schema module. No registry. | Cheap Phase 3 hook; versions are strings `"1"`. |
| D14 | Leading zeros (`"00.10"`, `"007"`) are **rejected**. Patterns must not allow them. Integers: `0` or `[1-9]\d*`. Fractional money/quantity: same integer part, then `.` + digits. | Left unspecified in Muse; lock it so snapshots and parsers do not drift. |
| D15 | Hypothesis is allowed with **bounded** strategies (see §5.4). The 200-item `line_items` case is a single unit test, not a Hypothesis draw. Boundary tables stay parametrized. | Original §22 asked for property tests; unbounded 200-item draws are slow and low-signal. |

Money pattern (after D14), for documentation:

```text
money    (≤2 dp):  ^(0|[1-9]\d*)(\.\d{1,2})?$
quantity (≤3 dp):  ^(0|[1-9]\d*)(\.\d{1,3})?$   then Decimal > 0
```

---

## 4. File-by-File Changes

### 4.1 New source files

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/__init__.py` | Empty package marker. Must not import FastAPI, SDKs, SQLAlchemy, or telemetry. |
| `src/structured_output_gateway/domain/types.py` | `CanonicalModel` (`extra="forbid"`, `canonical_json()`); `DecimalString2` / `DecimalString3` annotated types (str-pattern guard → `Decimal`, serializers per D3/D4, `WithJsonSchema` string+pattern). |
| `src/structured_output_gateway/domain/schemas/__init__.py` | Re-export the three model classes and their `SCHEMA_NAME` / `SCHEMA_VERSION` constants. No lookup/lifecycle. |
| `src/structured_output_gateway/domain/schemas/customer_profile_v1.py` | `SCHEMA_NAME = "customer_profile"`, `SCHEMA_VERSION = "1"`, `CustomerProfileV1`: `name` trimmed str 1–200; `email` EmailStr ≤320 after normalization; `age: StrictInt \| None` 0–130, default `None`. |
| `src/structured_output_gateway/domain/schemas/invoice_extraction_v1.py` | `InvoiceExtractionV1` + `InvoiceLineItemV1` per §4.2; `invoice_date: date`; `currency` `^[A-Z]{3}$`; `line_items` length 1–200; money = `DecimalString2`; `quantity` = `DecimalString3` with `> 0`. |
| `src/structured_output_gateway/domain/schemas/support_ticket_v1.py` | `SupportTicketV1`: `title` trimmed 5–200; `description` trimmed 10–4000; `category` / `priority` StrEnums. |

Do not create: `domain/validators/`, `domain/registry.py`, `domain/schema_projection.py`, `domain/serialization.py` (canonicalization lives on `CanonicalModel`).

### 4.2 New test and fixture files

| File | Contents |
|---|---|
| `tests/unit/test_domain_types.py` | Base config, `canonical_json` determinism/shape, DecimalString guard behaviors (including leading zeros, JSON numbers, zero-quantity forms). |
| `tests/unit/test_customer_profile_v1.py` | Full matrix §5.1. |
| `tests/unit/test_invoice_extraction_v1.py` | Full matrix §5.2 + nested error paths. |
| `tests/unit/test_support_ticket_v1.py` | Full matrix §5.3. |
| `tests/unit/test_schema_snapshots.py` | `model_json_schema()` == golden for all 3; two calls equal; `GOLDEN_UPDATE=1` helper. |
| `tests/unit/test_schema_properties.py` | Hypothesis properties §5.4. |
| `tests/unit/test_domain_imports.py` | Domain modules do not import FastAPI / SQLAlchemy / telemetry / provider SDKs. |
| `tests/golden/schemas/customer_profile.v1.schema.json` | Public snapshot. |
| `tests/golden/schemas/invoice_extraction.v1.schema.json` | Public snapshot. |
| `tests/golden/schemas/support_ticket.v1.schema.json` | Public snapshot. |
| `tests/fixtures/examples/customer_profile/valid-*.json` | Spec example + age-null + boundary-age. |
| `tests/fixtures/examples/invoice_extraction/valid-*.json` | Spec example + single-item + multi-fraction-digit cases. 200-item case generated in test code, not committed as a huge JSON file. |
| `tests/fixtures/examples/support_ticket/valid-*.json` | Spec example + min-length title/description + each category/priority. |

### 4.3 Modified files

| File | Change |
|---|---|
| `pyproject.toml` | Runtime: `email-validator` (compatible with Pydantic v2). Dev: `hypothesis>=6,<7`. |
| `AGENTS.md` | Phase note: Phase 0 complete; Phase 1 in progress / complete when this checklist passes. |

No changes: `config.py`, `main.py`, `api/`, `conftest.py`, `.github/workflows/ci.yml`.

---

## 5. Scenario Matrix (every row is a test)

Assert spec examples as **parsed objects** (and/or `canonical_json()` of a model built from the example), not as `sort_keys` byte-for-byte copies of the markdown.

### 5.1 `customer_profile:v1`

| Scenario | Expected |
|---|---|
| Spec example (`name`, `email`, `age=35`) | valid; canonical JSON object equals §4.1 example |
| `age` omitted | valid; serializes `"age": null` |
| `age` explicit `null` | valid; serializes `"age": null` |
| `name` length 1 and 200 | valid |
| `name` length 0 and 201 | rejected |
| `name` `"  John  "` | trimmed to `"John"` |
| `name` whitespace-only `"   "` | rejected (min length after trim) |
| `name` 201 chars of padding that trims to ≤200 | valid |
| `name` non-string (`123`, `null`) | rejected |
| `name` unicode (`"José"`) | valid; `canonical_json` preserves UTF-8 (`ensure_ascii=False`) |
| `email` valid; length exactly 320 after normalization | valid |
| `email` 321 chars after normalization | rejected |
| `email` clearly invalid (`foo`, `@b.com`) | rejected |
| `email` `a@b` | **spike-pinned** — accept or reject to match `EmailStr`, do not invent |
| `email` surrounding whitespace `" a@b.com "` | **spike-pinned** — match `EmailStr`; do not add a second trim policy |
| `email` uppercase domain | normalized per `EmailStr` (pin actual value in test) |
| `age` 0 and 130 | valid |
| `age` −1 and 131 | rejected |
| `age` `"35"` (string), `35.0` (float), `true` (bool) | rejected (strict int) |
| Extra top-level field | rejected (`extra="forbid"`) |

### 5.2 `invoice_extraction:v1`

| Scenario | Expected |
|---|---|
| Spec example | valid; canonical object equals §4.2 example (money as 2-dp strings, date `YYYY-MM-DD`, quantity `"2"`) |
| `line_items` length 1 and 200 | valid (200 generated in test code) |
| `line_items` length 0 and 201 | rejected |
| `invoice_number` length 1 / 100 | valid |
| `invoice_number` length 0 / 101 | rejected |
| `invoice_number` trimmed | yes |
| `invoice_date` `"2026-08-14"` | valid; serializes `"2026-08-14"` |
| `invoice_date` `"2026-02-30"` | rejected |
| `invoice_date` `"08/14/2026"` | rejected |
| `invoice_date` `"2026-08-14T00:00:00Z"` | expected reject; if spike shows lax `date` accepts it, STOP and decide — do not silently accept |
| `currency` `"USD"` | valid |
| `currency` `"usd"`, `"US"`, `"USDD"`, `"US1"`, `" USD"` | rejected |
| Money input `"200"`, `"200.0"`, `"200.00"` | valid; **canonical output always `"200.00"`** |
| Money `"200.001"`, `"-1.00"`, `"+5.00"`, `"1e2"`, `"NaN"`, `"Infinity"` | rejected |
| Money JSON number `200.00` / `200` | rejected |
| Money `"00.10"`, `"007"` | rejected (D14) |
| Large-precision money `"12345678901234567890.12"` | valid; exact round-trip as `"12345678901234567890.12"` |
| `quantity` `"0"`, `"0.0"`, `"0.000"` | rejected (`> 0` on Decimal) |
| `quantity` `"0.001"` | valid |
| `quantity` `"2"`, `"2.5"` | valid; canonical preserves `"2"` / `"2.5"` |
| `quantity` `"2.0001"`, `"-2"` | rejected |
| Line item missing field | rejected with nested path (e.g. `line_items.0.unit_price`) |
| Line item extra field | rejected |
| Extra top-level field | rejected |
| Arithmetic mismatch (line_total ≠ qty × price, bad subtotal/total) | **passes schema validation** — Phase 2; explicit layering test |

### 5.3 `support_ticket:v1`

| Scenario | Expected |
|---|---|
| Spec example | valid; canonical object equals §4.3 example |
| `title` 5 and 200 chars | valid |
| `title` 4 and 201 | rejected |
| `title` trimmed; whitespace-only rejected | per rule |
| `description` 10 and 4000 | valid |
| `description` 9 and 4001 | rejected |
| `description` trimmed | per rule |
| Each `category` value | valid |
| `"Billing"`, `"payments"` | rejected |
| Each `priority` value | valid |
| `"HIGH"`, `"critical"` | rejected |
| `security` + `low` | **passes schema validation** — Phase 2; explicit layering test |
| Extra field | rejected |

### 5.4 Cross-cutting / property tests (Hypothesis)

Keep strategies small. Do **not** draw 200 line items.

| Property | Method |
|---|---|
| Canonical JSON is deterministic | serialize same instance twice → identical string |
| Round-trip stability | valid instance → `canonical_json` → `json.loads` → validate → `canonical_json` identical |
| Age bounds | integers in/out of `[0, 130]` → accept/reject |
| Name length bounds | lengths 0 / 1 / 200 / 201 → reject / accept / accept / reject |
| `line_items` size bounds | sizes 0 / 1 / 3 / 201 with **minimal** valid items (size 200 is a unit test only) |
| Money format | regex-drawn strings with 3+ fraction digits / signs / exponents / leading zeros → rejected |
| Decimal precision | high-precision money strings with exactly 2 dp round-trip exactly |
| Malformed structures | extra keys, wrong types → `ValidationError` |
| Quantity zero-ish | `"0"`, `"0.0"`, `"0.00"`, `"0.000"` → rejected |

### 5.5 Snapshot and fixtures

- Each model: `json.dumps(model_json_schema(), indent=2, sort_keys=True) + "\n"` equals the committed golden file.
- Two consecutive generations are byte-identical.
- Every fixture example validates and round-trips canonically (parametrized).
- Public schema shows `additionalProperties: false` (or equivalent extra-forbid encoding) and enum values (spot asserts).
- Money/quantity schema nodes are `type: string` with the locked patterns (spot asserts).

---

## 6. Step-by-Step Implementation Order (TDD per §25.2)

Work in this order. Commit after each task that goes green.

### Task 1: Pre-flight and dependencies

- [ ] Confirm a clean git tree (`git status`).
- [ ] Add runtime `email-validator` and dev `hypothesis>=6,<7` to `pyproject.toml`.
- [ ] `pip install -e ".[dev]"`.
- [ ] Confirm `python -c "import email_validator, hypothesis"` succeeds.

### Task 2: Spike (timeboxed, scratchpad only — do not commit)

Throwaway script pinning Pydantic 2.x behaviors. Record findings in the PR description; they justify D2–D9.

- [ ] (a) `Decimal` default JSON Schema emission and `model_dump(mode="json")` form.
- [ ] (b) `EmailStr` normalization, max-length, whitespace, and whether `a@b` validates.
- [ ] (c) Lax `date` vs `"08/14/2026"` vs `"2026-08-14T00:00:00Z"`.
- [ ] (d) Strict-int JSON behavior including bool.
- [ ] If any behavior makes a §4 contract inexpressible → **stop**, propose an ADR. Do not silently deviate.

### Task 3: Shared types + `customer_profile:v1` (simplest schema)

- [ ] Write failing tests: `tests/unit/test_domain_types.py` (base + `canonical_json` only; DecimalString tests can wait until Task 5 if unused) and `tests/unit/test_customer_profile_v1.py` for §5.1.
- [ ] Run them; confirm they fail for the right reason.
- [ ] Implement `domain/types.py` (`CanonicalModel`, `canonical_json`) and `domain/schemas/customer_profile_v1.py`.
- [ ] Implement `tests/unit/test_domain_imports.py`.
- [ ] Green for customer + import boundary.
- [ ] Commit.

### Task 4: `support_ticket:v1`

- [ ] Write failing tests for §5.3.
- [ ] Implement `support_ticket_v1.py` with StrEnums.
- [ ] Green. Commit.

### Task 5: `invoice_extraction:v1` (most complex)

- [ ] Write failing tests for §5.2, including DecimalString guards, nested paths, 200-item unit test, and the arithmetic-mismatch **pass** layering test.
- [ ] Implement `DecimalString2` / `DecimalString3` in `domain/types.py` and the invoice models.
- [ ] Green. Commit.

### Task 6: Snapshots

- [ ] Write `tests/unit/test_schema_snapshots.py` with `GOLDEN_UPDATE=1` helper. Document that CI must not set the env var.
- [ ] First run with `GOLDEN_UPDATE=1` writes `tests/golden/schemas/*.json`.
- [ ] Hand-review snapshots against §4: extra forbid, string money/quantity, date, enums, titles.
- [ ] Commit golden files.
- [ ] Re-run **without** the flag → green.

### Task 7: Fixtures

- [ ] Add valid example JSON files listed in §4.2.
- [ ] Parametrized validate + round-trip tests → green. Commit.

### Task 8: Property tests

- [ ] Hypothesis suite §5.4 only, bounded strategies in the test file.
- [ ] Green. Commit.

### Task 9: Full gates (CI parity)

- [ ] `ruff check src tests`
- [ ] `ruff format --check src tests` (format first if needed)
- [ ] `mypy`
- [ ] `pytest`
- [ ] Grep: no `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE` or `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE` under `src/`.
- [ ] Confirm no `domain/validators/`, `registry.py`, projector, or new API routes.

### Task 10: Close-out

- [ ] Diff review: no unrelated edits, no contract drift, no logging of payloads (§25.2.7).
- [ ] Update `AGENTS.md` phase note.
- [ ] PR / checkpoint description includes the §25.5 learning summary:
  - problem solved;
  - why this boundary was chosen;
  - one simpler alternative rejected (e.g. model-wide `strict=True`, JSON numbers for money, `sort_keys`);
  - main failure modes;
  - how tests prove it;
  - which future metric would catch a regression (`structured_generation_validation_failures_total{layer=SCHEMA}`).

---

## 7. Verification Checklist (§25.4 evidence)

Do not claim Phase 1 complete from code inspection alone.

- [ ] Every §4.1–4.3 table row maps to ≥1 test (matrix §5 fully covered).
- [ ] Extra-field rejection tested on all 4 models (3 top-level + nested line item).
- [ ] Canonical serialization: deterministic, money always 2-dp strings, quantity preserves scale, ISO dates, exact Decimal round-trip, field order (no `sort_keys`).
- [ ] `"200"` money input canonicalizes to `"200.00"`; `"2"` quantity stays `"2"`.
- [ ] Quantity `"0"`, `"0.0"`, `"0.000"` rejected.
- [ ] Leading zeros rejected.
- [ ] Golden snapshots exist, are hand-reviewed, and pass without `GOLDEN_UPDATE`.
- [ ] Layering tests: invoice mismatch + `security`/`low` pass schema validation.
- [ ] No source-grounding codes anywhere in `src/` (grep).
- [ ] Domain import-boundary test passes.
- [ ] `ruff check`, `ruff format --check`, `mypy` (strict), `pytest` all pass fresh.
- [ ] CI workflow untouched and expected green on the PR.
- [ ] No raw-content logging introduced (Phase 1 should add none).
- [ ] `email-validator` is a runtime dependency; Hypothesis is dev-only.

---

## 8. Risks / Watch-outs

- **Pydantic defaults** (Decimal schema/dump, EmailStr details, date laxness) — resolved by Task 2 spike, pinned by tests; never left implicit.
- **`WithJsonSchema` overrides** bypass Pydantic’s constraint-derived schema — keep overrides minimal (D5) and let snapshots + spot asserts catch drift.
- **Hypothesis + strict mypy** — `@given` with explicit strategy types; strategies stay in the test file; no 200-item draws.
- **Scope creep** — strongest risk. Anything registry / provider / business-validator shaped is rejected at review.
- **`GOLDEN_UPDATE=1` left in the environment** — would rewrite snapshots in CI; never export it in the workflow.
- **Datetime-shaped date strings** — if the spike accepts `...T00:00:00Z`, that is a contract decision, not a silent pass.
- **Competing specs** — this file is the Phase 1 work list. `Implementation.md` remains product source of truth. If a later edit to `Implementation.md` contradicts §3 here, stop.

---

## 9. Learning Review (fill in at close-out)

Complete in the PR / checkpoint, in the learner’s own words (§25.5):

| Question | Answer |
|---|---|
| Why does this exist? | |
| What contract does it enforce? | |
| What can fail? | |
| Why is the chosen boundary appropriate? | |
| How do tests prove it? | |
| Simpler alternative rejected, and why? | |
| Which future metric would reveal a regression? | |

---

## 10. Explicitly Not Done When Phase 1 Ends

Phase 1 is not done merely because three Pydantic models parse the spec examples.

It is not done if:

- money still serializes as JSON numbers or as `"200"` instead of `"200.00"`;
- business rules were smuggled into `@model_validator`;
- public snapshots were hand-written and do not match `model_json_schema()`;
- a registry, projector, or `/v1` route appeared.

Stop at the phase boundary and request review.
