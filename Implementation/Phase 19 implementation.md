# Phase 19 — V1 Definition of Done Sign-off: Implementation Plan

> **Document role:** Executable Phase 19 plan. **This phase is not in the original §22 list** (which ended at Phase 18). It does not add product features.  
> **Status:** Proposed close-out (Grok, 2026-08-24). Implement only after the human accepts adding Phase 19 to `Implementation.md`.  
> **Source of truth:** `Implementation.md` §23 Definition of Done, §2.3 Success Criteria, §25.4 verification rules.  
> **Depends on:** Phase 18 docs so evidence can be linked.  
> **Authorship:** Grok. This is a **verify-and-stop** phase: map every DoD bullet to tests/docs, list gaps, freeze V1.

For agentic workers: **do not** implement missing phases to tick boxes unless the human says so. Record gaps. Do not change retry limits, schemas, or privacy to “pass” DoD.

**Hard gate.** Original plan had no Phase 19. If the human wanted only Phase 18, stop after 18. This file is the sign-off protocol.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `docs/v1-definition-of-done.md` — one row per §23 (and §2.3) bullet with `status: met | partial | gap`, evidence (pytest node ids, file paths, PR links), owner.

**Learn:** V1 is done when the **document** says so with evidence, not when generate returns JSON once (§23 Explicitly Not Done).

**Success criteria:**

1. Every Product / Correctness / Production Readiness / Delivery bullet has a row.
2. `gap` rows name the **phase** that owns the work (e.g. ready 404 → Phase 16) — no drive-by features in this PR.
3. `met` rows cite **fresh** commands (pytest ids, `alembic current`, curl) run in this phase, not folklore.
4. `AGENTS.md` states V1 frozen pending human sign-off; next is Phase 20 backlog **docs only**.
5. No application code except fixing **documentation** that the audit proved wrong.

---

## 2. In Scope / Out of Scope

**In scope**

- DoD matrix markdown.
- Re-run default pytest, ruff, mypy; record versions.
- Grep evidence: no source-grounding issue codes; no `create_all` in `create_app`; ready does/doesn’t probe LLM.
- Human sign-off checkbox (unsigned at PR open).

**Out of scope**

- Implementing Phase 13–17 leftovers to turn `gap` into `met` (that is those phases).
- V2 features.
- Changing §23.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Status vocabulary: `met` / `partial` / `gap` / `n/a` (V1 non-goal). | Honest. |
| D2 | `partial` requires a one-line residual risk (e.g. “limiter per-process only, A-06”). | |
| D3 | Sign-off is a dated line in the doc, not a git tag requirement. | |
| D4 | If generate works but persist-fail still returns `data`, that is **gap** on A-02 — do not mark Product success `met`. | §23 Explicitly Not Done. |
| D5 | No new FailureCode, schema, or route in this phase. | |

---

## 4. Files

| File | Contents |
|---|---|
| `docs/v1-definition-of-done.md` | Matrix. |
| `docs/v1-signoff.md` | Short: date, signer placeholder, git SHA. |
| `AGENTS.md` | Frozen / next 20. |

---

## 5. Matrix seed (complete in the phase)

Copy §23 headings. Examples:

| Bullet | Status | Evidence |
|---|---|---|
| Three schemas same endpoint | | `test_generations_api.py` |
| Canonical Pydantic data | | pipeline tests |
| Stable envelope | | `test_failures.py` + API |
| Separate retry domains | | `test_resilience.py` vs `test_structured_generation_repair.py` |
| Decimal invoice | | validator tests |
| No source-grounding codes | | grep |
| 3 logical / 5 calls / 60s | | policy + repair tests |
| Auth + per-process limits | | generations API + limiter doc |
| Migrations empty Postgres | | `test_migrations.py` or **gap** |
| Fail-closed persist | | orchestrator persist tests or **gap** |
| No PII in logs | | telemetry tests or **gap** |
| Container smoke | | Phase 16 or **gap** |
| Opt-in provider tests | | Phase 17 marker or **gap** |
| README/ADRs/Q&A | | Phase 18 |

---

## 6. Step-by-Step

1. Confirm Phase 19 is approved in Implementation.md.
2. Run default gates; paste summary into the DoD doc.
3. Fill matrix; grep grounding codes and LLM-on-ready.
4. List gaps with phase owners; **do not** implement them here.
5. Open sign-off section for the human.
6. Stop.

---

## 7. Verification Checklist

- [ ] Every §23 bullet has a status.
- [ ] Gaps are not silently coded in this PR.
- [ ] SHA recorded.
- [ ] No contract changes.

---

## 8. Explicitly Not Done

Not done because the matrix file exists but half the rows are blank.

Not done if this PR also “quickly” adds Docker/Redis/goldens to turn gaps green.

V1 **release** is the human signature, not the merge.
