# Phase 22 — Released Schema Evolution Playbook: Implementation Plan

> **Document role:** Executable Phase 22 plan. **Not in the original §22 list.** This is a **procedure** for adding a schema **version** under existing V1 rules (§4.4 / §9.3).  
> **Status:** Proposed post-V1 / V1-preserving docs (Grok, 2026-08-25). Implement only after the human accepts Phase 22 in `Implementation.md`.  
> **Source of truth:** `Implementation.md` §4.4 versioning, §6.4 maintainability, §9.3 adding a schema version, A-08, ADR-009.  
> **Depends on:** Phase 1–3 patterns (model, validator, registry, snapshots).  
> **Authorship:** Grok. **Do not ship a real `*:v2` schema in this phase** unless the human separately files an ADR + field spec. The deliverable is the playbook (and optionally a **test-only** dummy that never ships in the default registry).

For agentic workers: do not invent invoice v2 fields. Do not edit v1 model behavior. Do not add client-uploaded JSON Schema.

**Hard gate.** If the PR changes `CustomerProfileV1` / `InvoiceExtractionV1` / `SupportTicketV1` semantics, **revert**. Released versions are immutable.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `docs/schema-evolution.md` — checklist a developer follows to add `name` / `"2"` beside `"1"`.

**Learn:** API `/v1` ≠ schema version. Breaking field changes need a new schema version, not a silent edit.

**Success criteria:**

1. Playbook restates §4.4: immutable released versions; `latest_version` = highest numeric among non-disabled; disabled never callable; `"v1"` / `"1.0"` / `"01"` fail **registry build**.
2. Ordered steps match §9.3: examples/invariants → new model module (copy, don’t edit old) → validator → public + provider snapshots → tests (parse, business, API, golden) → register → compatibility notes → ADR if a cross-cutting rule changes.
3. States what **must not** happen: `@model_validator` absorbing business rules; source-grounding codes; orchestrator `if schema_name`; sending raw Pydantic schema to the provider.
4. Default registry in production still has exactly the three V1 keys unless a **separate**, approved schema-version PR lands later.
5. Optional: a **test-only** second version (`tests/` builder) proving `latest_version` numeric max and both keys callable — **not** in `build_default_registry()`. If Phase 3 already has this, the playbook **cites** those tests instead of duplicating.
6. No change to retry/privacy/public generate contract.

---

## 2. In Scope / Out of Scope

**In scope**

- `docs/schema-evolution.md`.
- `Learning/concepts/schema-versioning.md` (short).
- Cite existing registry tests for deprecated/disabled/latest.

**Out of scope**

- Shipping `customer_profile` version `"2"` with new fields.
- Client-uploaded schema, designer UI.
- Dual running two HTTP APIs.
- Editing v1 snapshots “to be nicer.”

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | New version = new module `*_v2.py`, new `SCHEMA_VERSION = "2"`, new validator class even if no-op. | §6.4 / §9.3. |
| D2 | Old version files are not edited except documentation comments. | Immutability. |
| D3 | Playbook requires both JSON Schema goldens **before** registry insert. | A-03. |
| D4 | `latest_version` numeric, not lexicographic (`"10"` > `"2"`). | A-08. |
| D5 | Optional fields with defaults still need a new external version unless compatibility is **proven** in writing in the ADR. | §4.4. |
| D6 | This phase does not add FailureCodes. | |

---

## 4. Files

| File | Contents |
|---|---|
| `docs/schema-evolution.md` | Checklist. |
| `Learning/concepts/schema-versioning.md` | Why API v1 vs schema `"2"`. |
| `docs/v2-charter.md` | Link only if Phase 21 exists: “schema v2 ≠ HTTP v2.” |

Do **not** add production registry rows.

---

## 5. Playbook checklist (lock)

```text
[ ] Written invariants and examples for the NEW version only
[ ] New Pydantic module; extra=forbid; no edits to v1 module behavior
[ ] Business validator (no-op if none); no source-grounding codes
[ ] Public snapshot + provider snapshot; CI equality tests
[ ] Unit/property/API/discovery tests for the new key
[ ] Registry entry active; v1 still callable
[ ] latest_version numeric among non-disabled
[ ] Orchestrator/route unchanged (no schema_name branches)
[ ] ADR if rounding, issue codes, or retry semantics moved
[ ] Discovery lists both; disabled omitted
```

---

## 6. Step-by-Step

1. Confirm human accepted Phase 22.
2. Grep that default registry is still three keys.
3. Write playbook + learning note; cite `test_registry.py`.
4. If registry tests missing a `"2"` numeric-latest case, add **test-only** fixtures — not production schemas.
5. Diff review: v1 models unchanged.
6. Stop. Do not implement invoice v2.

---

## 7. Verification Checklist

- [ ] Playbook matches §9.3 / A-08.
- [ ] Production registry key count unchanged.
- [ ] v1 modules byte-stable except comments.
- [ ] HTTP still `/v1`; schema version is a body field.
- [ ] No Redis/JWT/grounding.

---

## 8. Learning Review (fill at close-out)

| Question | Answer |
|---|---|
| Why is adding `age` default not a docs-only tweak? | |
| Why must the orchestrator not switch on schema name? | |
| What fails at startup if provider projection can’t represent v2? | |

---

## 9. Explicitly Not Done

Not done because a `v2.py` file was sketched “for later.”

Not done if v1 snapshots or field rules changed.

There is **no product Phase 23** implied. A real new schema version is a **new approved Implementation slice**, not this playbook PR.
