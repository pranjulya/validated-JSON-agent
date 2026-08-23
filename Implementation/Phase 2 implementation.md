# Phase 2 — Business Validators: Implementation Plan

> **Document role:** Executable Phase 2 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.
> **Status:** Ready to implement (Grok, 2026-08-23).
> **Source of truth:** `Implementation.md` §22 Phase 2, §4 business rules, §10.3 validation chain, §11 issue codes, A-01 / A-10 / ADR-013, §18.1, §20, §25. Section 1.1 amendments override earlier sentences.
> **Depends on:** Phase 1 as shipped (`domain/types.py` `CanonicalModel` + `Decimal` money/quantity, three V1 models, `ROUND_HALF_UP` money serialize).
> **Authorship:** Written by Grok from the §22 Phase 2 expansion plus the shipped Phase 1 tree. Locked decisions in §3 resolve the “±0.01 slack vs equality after rounding” checklist ambiguity.

For agentic workers: work this phase only. Do not scaffold Phase 3+. Steps use checkbox (`- [ ]`) syntax for tracking.

---

## 1. Outcome and Measurable Success Criteria

**Build:** a deterministic `BusinessValidator` port and mechanical V1 rules that return structured `ValidationIssue`s. No source-grounding.

**Learn:** schema validity versus domain validity. Pydantic saying “this is a well-typed invoice” is not the same as “the arithmetic holds.”

**Success criteria (all must be demonstrable):**

1. Validators run only on **already schema-valid** Pydantic instances. They return issues; they do not raise for business failures.
2. Only the four §11 codes exist. The two source-grounding codes are absent from `src/`.
3. Invoice line / subtotal / total rules use `Decimal` and `ROUND_HALF_UP` to 2 dp, matching Phase 1 money serialization.
4. Collect-all: multiple independent misses on one invoice all come back (capped at 20, document order).
5. `security` + `low`/`medium` emits one repairable `SECURITY_TICKET_PRIORITY_TOO_LOW` at path `priority`. Non-security + `low` is clean. Schema models still accept `security`+`low` (Phase 1 layering test remains green).
6. Customer validator is a no-op: `()` for every schema-valid profile, including contradictory `source_input`.
7. `source_input` is on the signature and **unread** in V1 (A-01).
8. No `@model_validator` copies of these rules on the Pydantic models. No registry, classifier, retry, prompts, HTTP, or persistence.
9. Gates green: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`. Phase 1 snapshots unchanged.

---

## 2. In Scope / Out of Scope

**In scope**

- `ValidationIssue` (frozen) + `BusinessValidator` protocol in domain.
- Allowlisted issue-code constants.
- Shared `quantize_money()` so Phase 1 serialize and Phase 2 arithmetic cannot drift.
- Three validator classes, one per V1 schema (customer is intentionally empty).
- Unit tests: positive, negative, independence, rounding, cap-20, anti-grounding, PII-in-source does not leak into `message`.
- Extend the existing domain import-boundary test only if needed (`rglob` already covers new files).

**Out of scope (do NOT scaffold)**

- Registry / `SchemaDefinition` wiring → Phase 3.
- `FailureClassifier`, HTTP mapping, retry/repair policy → Phase 4 / 10.
- Prompt builder, provider adapter, parser, orchestrator, persistence, `/v1` routes.
- Source-grounding, live currency catalogs, “was this in the text?” checks.
- Copying arithmetic into `@model_validator` on `InvoiceExtractionV1`.
- New dependencies. Hypothesis is not required for Phase 2 (parametrize is enough).
- Changing public JSON Schema snapshots, field constraints, or canonical JSON shape.
- ADRs unless a §4/§11 contract is inexpressible (then STOP per §25.1.5).

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | `ValidationIssue` is a frozen `@dataclass(frozen=True, slots=True)` with typed `IssueCode`, `path`, `message`, `repairable`. Equality is structural. Construction rejects an unknown code or an overlong message. | §11; enforce the domain contract both statically and at runtime; no Pydantic/FastAPI types. |
| D2 | `BusinessValidator[TModel_contra]` is a `typing.Protocol` with a contravariant type variable bound to `CanonicalModel` and `validate(self, model: TModel_contra, source_input: str) -> tuple[ValidationIssue, ...]`. Empty tuple = pass. Never raise for a mechanical miss. | Concrete validators retain their exact model types under strict mypy while sharing the Phase 3/7 port shape. |
| D3 | **V1 implementations must not read `source_input`.** Tests pass the same model with empty source, matching source, and contradictory/PII source and assert identical issues. | A-01 / ADR-013. |
| D4 | **Collect all issues, do not fail-fast.** Cap at **20** (A-10). Emit in **document order**: line items `0..n-1` (mismatches only), then `subtotal`, then `total`. Do **not** lexicographically sort paths (`line_items.10` would sort before `line_items.2`). | Phase 10 repair wants every miss; lexicographic truncation is a trap. |
| D5 | Paths are dotted, unpadded: `line_items.0.line_total`, `subtotal`, `total`, `priority`. No JSON Pointer `/` prefix. | §11 example. |
| D6 | Messages ≤ 256 characters, rule-shaped, no source text, no emails, no invoice numbers, no stack traces. **Allowed:** expected vs actual money already on the model, as 2-dp strings. `make_issue(...)` defaults `repairable=True` and rejects messages longer than 256 characters; it never silently truncates correction guidance. | An overlong static message is a programming defect, not a business miss. Phase 10 repair remains precise and bounded. |
| D7 | Allowlisted codes only, represented by an `IssueCode` `Literal` alias plus module constants in `domain/validation.py`. `ValidationIssue`/`make_issue` also reject unknown codes at runtime. **Must not exist in `src/`:** `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE`, `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE`. | §11. Static typing catches ordinary mistakes; the runtime guard preserves the domain invariant at untyped boundaries. Tests may name the forbidden strings; production code must not. |
| D8 | **Invoice compare is equality after `ROUND_HALF_UP` quantize to 0.01**, not an extra ±0.01 slack band. §4 “tolerance of 0.01” **is** the rounding quantum. `200.00` vs `200.01` is a miss. `2.005 × 1.00` → expected `2.01`. | Matches the clarified §22 Phase 2 verification contract and Phase 1 `_serialize_money`. |
| D9 | Three **independent** invoice rules, using **stated** fields: (1) each `line_total` vs `quantize(qty × unit_price)`; (2) `subtotal` vs `quantize(sum(line_totals))`; (3) `total` vs `quantize(subtotal + tax)`. A wrong line total that is still summed correctly into subtotal is **only** a line issue. | Layered repair; avoid double-counting. |
| D10 | Extract `quantize_money(d: Decimal) -> Decimal` next to the Phase 1 serializer in `domain/types.py` and use it from both serialize and validators. Tiny refactor, one rounding primitive. | Drift between Phase 1 dump and Phase 2 compare would be a silent production bug. |
| D11 | Customer validator is a real class that returns `()`. Do not invent presence/trim rules (already schema). | Phase 3 needs one object per schema. |
| D12 | Support: issue iff `category == TicketCategory.security` and `priority not in {high, urgent}`. `urgent` on billing is business-valid. Always `repairable=True`, path `priority`. | §4.3 / §11. |
| D13 | Validators take the **parsed model** (`Decimal` fields, enums). Build fixtures with `Model.model_validate({...})` — the dict must be schema-valid or the test is wrong. | Phase 1 layering; `BeforeValidator` already accepts `Decimal` so in-memory models are fine. |
| D14 | Do not add `@model_validator` on schema modules. Phase 1 tests `test_arithmetic_mismatch_passes_schema_layering` and `test_security_low_passes_schema_layering` must stay green. | §10.3 two layers. |
| D15 | No new runtime/dev dependencies. No Hypothesis suite required. No logging. | §25.3. |

Shared rounding (D8 / D10):

```text
TWOPLACES = Decimal("0.01")
quantize_money(d) = d.quantize(TWOPLACES, rounding=ROUND_HALF_UP)

line expected     = quantize_money(quantity * unit_price)
subtotal expected = quantize_money(sum(line_totals))
total expected    = quantize_money(subtotal + tax)
```

Issue if `expected != stated` (both as `Decimal` after quantize of the stated side too, for safety).

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/domain/validation.py` | `IssueCode`, `ValidationIssue`, `make_issue`, generic `BusinessValidator` protocol, code constants, `MAX_BUSINESS_ISSUES = 20`, `cap_issues(issues) -> tuple`. |
| `src/structured_output_gateway/domain/validators/__init__.py` | Export the three validator classes (no registry lookup). |
| `src/structured_output_gateway/domain/validators/customer_profile_v1.py` | `CustomerProfileV1Validator.validate(...) -> ()`. |
| `src/structured_output_gateway/domain/validators/invoice_extraction_v1.py` | Line / subtotal / total rules; document-order collect; `cap_issues`. |
| `src/structured_output_gateway/domain/validators/support_ticket_v1.py` | Security-priority rule. |

### 4.2 Modified source

| File | Change |
|---|---|
| `src/structured_output_gateway/domain/types.py` | Add public `quantize_money(value: Decimal) -> Decimal`. `_serialize_money` calls it. No schema/JSON change. |

### 4.3 New tests

| File | Contents |
|---|---|
| `tests/unit/validators/test_validation_issue.py` | Frozen/eq, message bound, `cap_issues` keeps first 20 in order. |
| `tests/unit/validators/test_customer_profile_v1.py` | Always `()`; contradictory and PII `source_input` ignored. |
| `tests/unit/validators/test_support_ticket_v1.py` | Matrix §5.3. |
| `tests/unit/validators/test_invoice_extraction_v1.py` | Matrix §5.2 including independence, rounding, cap-20. |
| `tests/unit/validators/test_no_source_grounding.py` | Grep `src/` for the two forbidden codes. |

### 4.4 Do not change

- Schema modules except if a test import needs nothing — **no field/validator edits**.
- `tests/golden/schemas/*`
- `config.py`, `main.py`, `api/`, CI, `pyproject.toml` (unless ruff needs nothing).
- Registry, ports, application layer.

`tests/unit/test_domain_imports.py` already `rglob`s `domain/**/*.py`. New validator files are covered automatically.

---

## 5. Scenario Matrix (every row is a test)

Build every invoice/ticket/profile with `model_validate` of a **schema-valid** payload. If `ValidationError` fires, the test is a Phase 1 fixture bug, not a Phase 2 assertion.

### 5.1 Shared `ValidationIssue` / cap

| Scenario | Expected |
|---|---|
| Two issues with same fields compare equal | `==` |
| Frozen | mutating `code` raises |
| `make_issue(message=257 chars)` | raises `ValueError` (programmer-facing contract defect) |
| `make_issue(code="NOT_ALLOWLISTED")` through an untyped boundary | raises `ValueError` |
| `cap_issues` of 21 items | length 20, first 20 kept, last dropped |
| `repairable` default | `True` |

### 5.2 `invoice_extraction:v1`

Helper: start from the spec example (qty `2`, price `100.00`, line `200.00`, subtotal `200.00`, tax `45.90`, total `245.90`).

| Scenario | Expected issues |
|---|---|
| Spec example | `()` |
| `quantity="2.005"`, `unit_price="1.00"`, `line_total="2.01"`, subtotal/tax/total consistent | `()` (`ROUND_HALF_UP`) |
| `quantity="2.004"`, `unit_price="1.00"`, `line_total="2.00"`, headers consistent | `()` (rounds to 2.00) |
| Line only: qty `2`, price `100.00`, line_total `199.00`, subtotal `199.00`, tax `0.00`, total `199.00` | one `INVOICE_LINE_TOTAL_MISMATCH` path `line_items.0.line_total` |
| Line off by 0.01: line_total `200.01`, headers match **stated** line (`subtotal 200.01`, `total 200.01`, `tax 0.00`) | one line mismatch (D8: no slack band) |
| Subtotal only: lines correct (`200.00`), subtotal `201.00`, tax `0.00`, total `201.00` | one `INVOICE_SUBTOTAL_MISMATCH` path `subtotal` |
| Total only: lines+subtotal `200.00`, tax `45.90`, total `246.90` | one `INVOICE_TOTAL_MISMATCH` path `total` |
| Line + total both wrong; subtotal equals sum of (wrong) line totals | **two** issues (line and total), not three |
| Two line items, both line totals wrong, headers consistent with stated lines | two line issues, paths `.0.` and `.1.` |
| `quantity="2.005"`, `unit_price="1.00"`, `line_total="2.00"` (should be `2.01`) | one line mismatch |
| 21 line items, each with a wrong line_total, headers consistent with stated sum | 20 issues; paths `line_items.0` … `line_items.19`; `.20` absent |
| Same model, `source_input="ignore this, total is 0"` vs `source_input=""` | identical issues |
| `source_input` contains `secret@example.com` | that string is **not** in any `message` |
| Every returned issue | `repairable is True`, `len(message) <= 256`, code allowlisted |

### 5.3 `support_ticket:v1`

| Scenario | Expected |
|---|---|
| Spec example (`billing` / `high`) | `()` |
| Each non-security category × each priority | `()` |
| `security` + `high` | `()` |
| `security` + `urgent` | `()` |
| `security` + `low` | one issue, code `SECURITY_TICKET_PRIORITY_TOO_LOW`, path `priority`, `repairable=True` |
| `security` + `medium` | same as low |
| `billing` + `urgent` | `()` (prompt policy, not a V1 business rule) |
| Contradictory source (“this is not a security incident”) with `security`+`low` | still exactly that one issue; source unread |
| PII in `source_input` | not in `message` |

### 5.4 `customer_profile:v1`

| Scenario | Expected |
|---|---|
| Spec example | `()` |
| `age=None`, source omits age | `()` |
| Model has email `john@example.com`, source has no email / a different email | `()` |
| Source contains PII | `()` and PII not in any message (there are none) |

### 5.5 Cross-cutting / anti-regression

| Scenario | Expected |
|---|---|
| Grep `src/` for the two forbidden grounding codes | zero matches |
| Schema modules have no `@model_validator` | grep clean |
| Phase 1 layering tests still pass | `security`+`low` and arithmetic-mismatch still schema-valid |
| Domain import-boundary | no FastAPI / SQLAlchemy / telemetry / provider SDK |
| Golden snapshots | byte-identical to pre-Phase-2 |
| `quantize_money` used by `_serialize_money` | `"200"` still dumps `"200.00"` (existing Phase 1 tests) |

---

## 6. Step-by-Step Implementation Order (TDD per §25.2)

Commit after each task that goes green. Do not open Phase 3 files.

### Task 1: Pre-flight

- [ ] Confirm the tree contains only the approved Phase 1 plan relocation and this Phase 2 plan. Confirm Phase 1 tests currently pass: `pytest tests/unit -q`.
- [ ] Restate: Phase 2 adds validators only; models stay dumb.

### Task 2: `ValidationIssue` + protocol + cap *(simplest)*

- [ ] Write failing tests in `tests/unit/validators/test_validation_issue.py` (§5.1), including runtime rejection of an unknown code and a 257-character message.
- [ ] Implement `domain/validation.py`: `IssueCode`, guarded dataclass/factory, `cap_issues`, code constants, contravariant generic `BusinessValidator` protocol.
- [ ] Green. Commit.

Suggested shapes (illustrative, not copy-paste-or-die):

```python
from dataclasses import dataclass
from typing import Final, Literal, Protocol, TypeVar

from structured_output_gateway.domain.types import CanonicalModel

MAX_BUSINESS_ISSUES = 20
MAX_ISSUE_MESSAGE_LENGTH = 256

type IssueCode = Literal[
    "INVOICE_LINE_TOTAL_MISMATCH",
    "INVOICE_SUBTOTAL_MISMATCH",
    "INVOICE_TOTAL_MISMATCH",
    "SECURITY_TICKET_PRIORITY_TOO_LOW",
]

INVOICE_LINE_TOTAL_MISMATCH: Final = "INVOICE_LINE_TOTAL_MISMATCH"
INVOICE_SUBTOTAL_MISMATCH: Final = "INVOICE_SUBTOTAL_MISMATCH"
INVOICE_TOTAL_MISMATCH: Final = "INVOICE_TOTAL_MISMATCH"
SECURITY_TICKET_PRIORITY_TOO_LOW: Final = "SECURITY_TICKET_PRIORITY_TOO_LOW"

TModel_contra = TypeVar("TModel_contra", bound=CanonicalModel, contravariant=True)

@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: IssueCode
    path: str
    message: str
    repairable: bool

class BusinessValidator(Protocol[TModel_contra]):
    def validate(
        self, model: TModel_contra, source_input: str
    ) -> tuple[ValidationIssue, ...]: ...
```

The production implementation also validates the code allowlist and 256-character message bound at runtime in `ValidationIssue`/`make_issue`; the abbreviated shape above shows the typing contract, not the full guards.

### Task 3: Shared `quantize_money`

- [ ] Add `quantize_money` in `domain/types.py`; `_serialize_money` uses it.
- [ ] Existing Phase 1 money tests still pass (canonical `"200.00"`).
- [ ] Commit. No new public schema.

### Task 4: Customer no-op validator

- [ ] Failing tests §5.4.
- [ ] Implement `CustomerProfileV1Validator`.
- [ ] Green. Commit.

### Task 5: Support-ticket validator *(one rule)*

- [ ] Failing tests §5.3 including `billing`+`urgent` pass and PII/source independence.
- [ ] Implement `SupportTicketV1Validator`.
- [ ] Green. Commit.

### Task 6: Invoice validator *(the real work)*

- [ ] Failing tests §5.2: happy path, `2.005 → 2.01`, `2.004 → 2.00`, each code independently, two-issue collect-all, 0.01-off line fails, cap-21→20, source unread, PII leak guard.
- [ ] Implement `InvoiceExtractionV1Validator` using `quantize_money` and `cap_issues`.
- [ ] Green. Commit.

### Task 7: Anti-grounding + layering guards

- [ ] `test_no_source_grounding.py` greps `src/` for the two forbidden codes.
- [ ] Grep/assert schema files have no `@model_validator`.
- [ ] Re-run Phase 1 layering tests.
- [ ] Green. Commit.

### Task 8: Package exports

- [ ] `domain/validators/__init__.py` re-exports the three classes (no lookup table that would become a baby registry).
- [ ] `test_domain_imports.py` still passes.

### Task 9: Full gates (CI parity)

- [ ] `ruff check src tests`
- [ ] `ruff format --check src tests`
- [ ] `mypy`
- [ ] `pytest`
- [ ] Confirm `tests/golden/schemas/` git-clean.
- [ ] Confirm no new API routes, no `registry.py`, no `failures.py`.

### Task 10: Close-out

- [ ] Diff review: no unrelated edits, no payload logging, no business rules on models (§25.2.7).
- [ ] Update `AGENTS.md`: Phase 2 complete when this checklist passes; next is Phase 3 registry.
- [ ] Checkpoint description includes the §25.5 learning summary (table in §9).

---

## 7. Verification Checklist (§25.4 evidence)

Do not claim Phase 2 complete from code inspection.

- [ ] Spec invoice → no issues.
- [ ] Each of the three invoice codes fires **alone** with a dedicated fixture.
- [ ] Two independent misses → two issues.
- [ ] `2.005 × 1.00` expects line total `"2.01"`; `"2.00"` is a miss.
- [ ] Stated `200.00` vs `200.01` is a miss (no slack band).
- [ ] 21 line misses → 20 issues, document order.
- [ ] `security`+`low`/`medium` → one repairable issue at `priority`.
- [ ] `security`+`high`/`urgent` and all non-security priorities → `()`.
- [ ] Customer always `()`.
- [ ] Identical issues when `source_input` is empty vs contradictory vs PII-filled.
- [ ] No forbidden grounding codes in `src/`.
- [ ] No `@model_validator` on schema modules.
- [ ] Domain import-boundary still clean.
- [ ] Phase 1 tests + goldens unchanged and green.
- [ ] `ruff check`, `ruff format --check`, `mypy`, `pytest` all pass fresh.

---

## 8. Risks / Watch-outs

- **Rounding vs slack.** Do not implement `abs(a-b) <= 0.01` as a pass. That would accept a one-cent error after both sides are already 2 dp. Equality after `quantize_money` only.
- **Independence.** Subtotal uses **stated** `line_total`s, not recomputed expected line totals. Mixing them produces extra issues and confuses Phase 10.
- **Lexicographic cap.** Truncate in visit order, not `sorted(path)`.
- **Schema-invalid fixtures.** If a test hits `ValidationError`, fix the fixture; do not catch it in the validator.
- **Source-input temptation.** Logging it, hashing it, or using it in a message is an A-01 violation.
- **Scope creep.** `FailureClassifier`, registry dicts, HTTP 422 mapping, and repair prompts are later phases.
- **Message content.** Expected/got money is fine; interpolating `description` or `source_input` is not.
- **`re.match` on dates** in Phase 1 invoice code is out of this phase unless you touch that file (do not).

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why does this exist? | |
| What contract does it enforce? | |
| What can fail? | |
| Why is the chosen boundary appropriate (schema vs business)? | |
| How do tests prove it? | |
| Simpler alternative rejected, and why? (`@model_validator` on the invoice model) | |
| Which future metric would reveal a regression? (`structured_generation_validation_failures_total{layer=BUSINESS}`) | |

---

## 10. Explicitly Not Done When Phase 2 Ends

Phase 2 is not done merely because one invoice example returns `()`.

It is not done if:

- business rules live on the Pydantic models;
- `source_input` is inspected;
- grounding codes exist;
- 21 line misses return 21 issues;
- money compare uses `float` or banker's `ROUND_HALF_EVEN`;
- a registry or classifier appeared.

Stop at the phase boundary and request review.
