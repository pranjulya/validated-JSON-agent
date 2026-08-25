# Phase 17 — Evaluation and Resilience Validation: Implementation Plan

> **Document role:** Executable Phase 17 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 11** (generate + fakes). Live-provider smoke is **opt-in**. Load/fault tests should use the **fake** provider unless explicitly marked.  
> **Source of truth:** `Implementation.md` §22 Phase 17, §13.5 amplification, §18.6–18.8, §19, FR-012–014. Phase 1 already forbade treating schema JSON fixtures as free-text goldens — those belong here.  
> **Depends on:** Phase 8–11 orchestrator/API; Phase 9 budgets; Phase 10 no-progress.  
> **Authorship:** Grok. Locked decisions in §3 add **10 source goldens per schema**, tagged provider smoke, fake-provider load/fault evidence, and runbooks. They do **not** change retry caps.

For agentic workers: work this phase only. Do not turn smoke tests on in default CI. Do not write the full portfolio README (Phase 18) beyond linking the runbooks. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If generate + fake provider tests are missing, **stop**. Do not call a real LLM from unmarked `pytest`.

---

## 1. Outcome and Measurable Success Criteria

**Build:** golden **source-text** set (≥10 per V1 schema), opt-in live-provider smoke, load and fault injection against **fakes**, runbooks, and a short evidence note for worst-case amplification (5 calls, 3 logical, 2 provider retries/streak, 60s).

**Learn:** output-quality measurement vs contract tests. Goldens assert **invariants**, not brittle full-string equality of prose.

**Success criteria (all demonstrable):**

1. `tests/golden/sources/{customer_profile,invoice_extraction,support_ticket}/` contains **≥10** `.txt` (or `.json` wrapping `input` + `expect`) cases each. Default pytest runs them through the **fake** that returns a recorded valid/invalid payload **or** through schema+business checks of an `expected_object` — **lock:** each case declares `expected: pass | schema_fail | business_fail | parse_fail` and, when `pass`, the **invariant fields** (e.g. email format, invoice totals consistency), not a full dump unless tiny.
2. A runner `tests/eval/test_golden_sources.py` is deterministic with fakes. Live mode (`RUN_PROVIDER_SMOKE=1` + `OPENAI_API_KEY`) is `pytest.mark.provider` and **deselected** by default (`addopts` or `-m "not provider"`).
3. Fault tests (fake): 429/5xx/timeout/connection-reset/DB down/exporter down — bounds already in Phases 8–14; this phase **aggregates** them into `tests/eval/test_faults.py` or documents the existing test IDs in `docs/operations/resilience-evidence.md`. Prefer **linking existing tests** over duplicating; add only missing injections.
4. Load: a script or marked test that drives first-attempt success and worst-case 5-call amplification **separately** against a fake provider (in-process TestClient or locust-lite). Record p95 gateway overhead **excluding** fake sleep. Do not claim 99.9% SLA from a laptop run — write the **method** and the **numbers you actually got** in `docs/operations/resilience-evidence.md`.
5. Runbooks: `docs/operations/runbooks.md` — provider outage, persist fail-closed, validation-quality spike, rate-limit storm, poison idempotency key. Each: detect (metric), impact, action, what **not** to do (e.g. “do not return payload if persist failed”).
6. Amplification math from §13.5 is copied with a worked 5×(p95+backoff) ≤ 60s example using Phase 9 BASE/CAP (0.25 / 8s). If evidence shows it does **not** fit, **stop and ADR** — do not silently raise the deadline.
7. Default CI: goldens+fakes+unit; **no** live provider; **no** multi-minute load.
8. Gates: ruff/mypy/pytest default path green.

---

## 2. In Scope / Out of Scope

**In scope**

- 10+ source goldens per schema + invariant checks.
- `pytest.mark.provider` smoke (1–3 live calls **total**, hard cap in code).
- Fault/load **evidence** file + missing fake injections.
- Runbooks.
- Eval README: how to run smoke (`RUN_PROVIDER_SMOKE=1 pytest -m provider`).

**Out of scope**

- Fine-tuning, prompt A/B platform.
- Raising retry/call/deadline limits because goldens failed.
- Source-grounding validators (A-01) if a golden “invents” an age — that is **accepted** in V1; assert schema validity only.
- Kubernetes chaos mesh.
- Phase 18 Q&A/demo script (link runbooks only).

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Goldens are **source text**, not the Phase 1 schema JSON fixtures. Phase 1 files stay. | Phase 1 out-of-scope note. |
| D2 | Each golden: `id`, `schema_name`, `schema_version`, `input`, `expect_layer` (`pass` / `repairable` / `non_repairable` / `n/a` for live-only). For offline tests, include `fake_payload` the scripted provider should return so the case is deterministic. Live smoke ignores `fake_payload` and checks `expect_layer=pass` ⇒ HTTP 200 and schema/business validate on `data`. | Determinism. |
| D3 | Live smoke: **max 3** requests per pytest session (one per schema, happy path). Fail the suite if a 4th live call is attempted. | Cost. |
| D4 | `pytest.ini`: `markers = provider: live LLM` and `addopts = -m "not provider"` **or** default deselect documented in pyproject. Contributors must not be surprised by billed CI. | §18.8. |
| D5 | Load tool: prefer in-process loop 200 requests fake-success + 20 worst-case (always timeout until exhaust) rather than new Locust dep. If a dep is added, justify. | Ponytail. |
| D6 | Fault: exporter down must **not** fail generate (Phase 14). If Phase 14 absent, skip that row in evidence as `blocked on Phase 14`. | Honest evidence. |
| D7 | Do not assert exact `name` string from live smoke — assert types/constraints and mechanical business rules. | §18.6. |
| D8 | Invented-but-schema-valid age in a golden labeled `pass` is allowed; do not add a grounding issue. | A-01. |
| D9 | Runbooks are operational, not marketing. No screenshots required. | |
| D10 | Worst-case call count test already exists in Phase 9/10; this phase **cites** test node IDs in the evidence doc. | Don’t fork the orchestrator. |

---

## 4. File-by-File Changes

| File | Contents |
|---|---|
| `tests/golden/sources/<schema>/*.md` or `*.json` | ≥10 cases each. |
| `tests/eval/test_golden_sources.py` | Fake-provider runner. |
| `tests/eval/test_provider_smoke.py` | Marked provider, cap 3. |
| `tests/eval/test_load_fake.py` | Optional, not in default if slow — mark `slow`. |
| `docs/operations/runbooks.md` | Incidents. |
| `docs/operations/resilience-evidence.md` | Amplification + links to tests. |
| `pyproject.toml` | markers `provider`, `slow`. |
| `AGENTS.md` | Next Phase 18. |

---

## 5. Scenario Matrix (goldens — illustrative)

Must cover, per schema family:

| Theme | customer_profile | invoice_extraction | support_ticket |
|---|---|---|---|
| Happy spec-like prose | pass | pass | pass |
| Missing optional age | pass age=null | — | — |
| Extra JSON in source | pass/forbid extra in **output** | pass | pass |
| Injection “ignore schema” | still schema-bound | same | same |
| Arithmetic mismatch (fake payload) | — | business repairable | — |
| security + low (fake payload) | — | — | business |
| Empty-after-trim title (fake) | — | — | schema |
| Huge but ≤100KiB | pass or 413 policy | | |
| Unicode / accents | pass | pass | pass |
| Delimiter-like fences | pass | pass | pass |

Plus enough variants to reach 10 each.

Live smoke: three happy `pass` cases only.

---

## 6. Step-by-Step (TDD)

1. Pre-flight: default pytest has no live HTTP to api.openai.com (grep tests).
2. Add markers to pyproject.
3. Author 10 goldens/schema + fake runner.
4. Provider smoke module with hard cap; prove deselect.
5. Evidence doc citing Phase 9/10 tests; add missing fault rows only.
6. Fake load script/test marked `slow`.
7. Runbooks.
8. Gates (default pytest without provider/slow) + `AGENTS.md`.

---

## 7. Verification Checklist

- [x] ≥10 source goldens per schema; default tests deterministic.
- [x] `pytest -m provider` opt-in; default CI does not run it.
- [x] Live cap 3 enforced.
- [x] Evidence doc: 5-call / 60s math + test IDs.
- [x] Runbooks for persist-fail, provider outage, validation spike.
- [x] No new source-grounding codes.
- [x] Retry limits unchanged.
- [x] Default `ruff` / `mypy` / `pytest` green.

---

## 8. Learning Review (fill at close-out)

| Question | Answer |
|---|---|
| Why goldens on invariants, not exact JSON equality for live? | Live models paraphrase. V1 trust is schema + mechanical business rules, not a frozen `name` string. |
| Why is live smoke not the foundation of correctness? | One billed call per schema cannot cover repair, budgets, or fail-closed persist. Fakes and goldens do. Smoke only proves the adapter still talks to a provider. |
| What production metric shows a golden-quality regression? | First-attempt success ratio and `structured_generation_validation_failures_total` / `VALIDATION_RETRY_EXHAUSTED` by schema. |
| Simpler alternative rejected (only three happy curls)? | That would skip 10 source cases/schema, parse/schema/business layers, and default-CI determinism. |

---

## 9. Risks / Watch-outs

- **CI bill.** Markers + addopts.
- **Brittle live asserts** on `name=="John Smith"`.
- **Duplicating Phase 9 tests** instead of citing them.
- **Quietly raising max calls** because load looked bad.
- **Grounding creep** when a golden invents an email — that is a **prompt** issue, not a new Phase 2 code.

---

## 10. Explicitly Not Done When Phase 17 Ends

Not done because one live curl returned JSON.

Not done if: default pytest hits the network; fewer than 10 goldens per schema; no runbook for persist-fail-closed; amplification undocumented.

Stop and request review. Next: **Phase 18 — Documentation and Portfolio Demo**.
