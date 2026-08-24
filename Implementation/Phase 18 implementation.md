# Phase 18 — Documentation and Portfolio Demo: Implementation Plan

> **Document role:** Executable Phase 18 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready after Phases 11–17 exist in *some* form; write to the **current** repo (do not document endpoints that 404).  
> **Source of truth:** `Implementation.md` §22 Phase 18, §20 `docs/` + `Learning/`, §21 learning path, §23 Delivery bullets, §24 ADR candidates.  
> **Depends on:** a runnable service (at least discovery + generate + live). Cite missing later phases honestly (`not shipped`) instead of inventing them.  
> **Authorship:** Grok. This phase is **documentation**. No new retry limits, schemas, providers, or HTTP routes.

For agentic workers: work this phase only. Do not implement Phase 19/20 product ideas. Do not “fix” V1 by adding Redis/JWT while writing the README. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If README still says “Phase 0 is foundation only” while generate exists, this phase **must** replace that lie. If a documented curl cannot be reproduced, fix the **doc** or mark the feature unshipped — do not silently add code to make a screenshot work unless it is a one-line doc bug.

---

## 1. Outcome and Measurable Success Criteria

**Build:** README a new developer can follow; API examples; ADRs for decisions that actually shipped; operations index; `Learning/` notes; interview Q&A; a timed demo script.

**Learn:** explain decisions and limitations clearly. The portfolio artifact is the *system*, not a chatbot transcript.

**Success criteria (all demonstrable):**

1. README: purpose, requirements, setup, run (local + compose if Phase 16 exists), auth, three schema names, example `POST /v1/generations`, test/quality commands, **limitations** (mechanical validators, per-process limits, no source-grounding).
2. `docs/api/examples.md` (or equivalent): happy 200, 401, 404/409 schema, 422 exhausted/validation, 413, 429, 503 persist-fail **if** those paths exist; copy-pasteable `curl` with `Authorization: Bearer`.
3. `docs/decisions/ADR-00N-*.md` for **shipped** decisions among ADR-001–016. Unshipped ADRs get a one-line `status: proposed` stub **or** are omitted with a table in `docs/decisions/README.md`. Do not write fake “accepted” ADRs for unbuilt Redis.
4. `docs/operations/README.md` indexes runbooks, alerts, limiter, evidence from Phases 14–17 if those files exist.
5. `Learning/` matches §20: `README.md`, `learning-path.md` (the 15 topics in §21 in the learner’s words, **not** a paste of Implementation.md), at least one `concepts/` note (trust chain), one `scenarios/` walkthrough, `interview/questions-and-answers.md` (≥10 Qs covering retry domains, Pydantic vs provider schema, A-01, A-02, A-06, A-11).
6. `docs/demo/script.md`: 10–15 minute path (discover → generate customer → invoice mismatch repair **via fake or recorded** → error envelope → live/ready). No PII. No live key required for the default demo (fake or committed cassette).
7. A reviewer who has not seen the code can start from README, run tests, and answer: “What is trusted output?” and “Why two retry counters?”
8. No new runtime dependency, route, or schema.

---

## 2. In Scope / Out of Scope

**In scope**

- Rewrite root `README.md` (it is still Phase 0 text).
- `docs/api/`, `docs/decisions/`, `docs/operations/README.md`, `docs/demo/script.md`.
- `Learning/**` as in §20.
- Links only — do not duplicate `Implementation.md`.
- Honest “V1 does not” list from §2.2.

**Out of scope**

- New endpoints, dashboards UI, extra providers.
- Filling empty Grafana.
- Phase 19 sign-off spreadsheet as a substitute for this prose.
- Restating every phase plan.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | README is the front door; `Implementation.md` remains SoT. README must not contradict §4 field semantics. | |
| D2 | Example `input` texts are synthetic (Jane Q. Public, `user@example.com`). | Privacy. |
| D3 | ADRs use the §24 template: context, decision, alternatives, consequences, reversal. Status `accepted` only if code matches. | §24. |
| D4 | Learning notes are **short** (≤200 lines each). No dump of Implementation.md. | §21 last sentence. |
| D5 | Demo default path uses TestClient/fake or compose + stub; live OpenAI is an **optional appendix**. | Cost / CI. |
| D6 | Document per-process rate limits and “no Redis” explicitly. | A-06. |
| D7 | Document fail-closed persist (no payload on 503). | A-02. |
| D8 | Do not claim factual extraction accuracy. | A-01 / §2.2. |

---

## 4. File-by-File Changes

| File | Contents |
|---|---|
| `README.md` | Operator + developer front door. |
| `docs/api/examples.md` | Curls. |
| `docs/decisions/README.md` | Index + status. |
| `docs/decisions/ADR-00*.md` | Shipped decisions. |
| `docs/operations/README.md` | Index. |
| `docs/demo/script.md` | Timed demo. |
| `Learning/README.md` | How to use the folder. |
| `Learning/learning-path.md` | §21 topics, original wording. |
| `Learning/concepts/trust-chain.md` | Parse → Pydantic → business. |
| `Learning/concepts/retry-domains.md` | Provider vs repair. |
| `Learning/scenarios/first-generation.md` | Walkthrough. |
| `Learning/interview/questions-and-answers.md` | ≥10 Qs. |
| `AGENTS.md` | When implementing: V1 docs complete; next Phase 19 sign-off **if accepted**. |

---

## 5. Scenario Matrix (docs review)

| Reader task | Passes if |
|---|---|
| Fresh clone, README setup | tests run |
| Copy happy curl | 200 or documented skip (no key/DB) |
| “Is output grounded in source?” | README says **no** (mechanical only) |
| “Why 429 on replica 2?” | limiter doc / README A-06 |
| Interview Q: two retry domains | Q&A names provider vs validation |
| Demo without OpenAI | script completes |

---

## 6. Step-by-Step

1. Inventory what is actually shipped (routes, compose, postgres, idempotency, metrics).
2. Rewrite README; delete Phase 0-only claims.
3. API examples matching OpenAPI/real handlers.
4. ADR index + accepted ADRs for shipped items.
5. Operations index.
6. Learning path + 2 concept notes + Q&A.
7. Demo script dry-run.
8. Diff review: no code except broken links/comments.
9. `AGENTS.md`.

---

## 7. Verification Checklist

- [ ] README runnable and current.
- [ ] Examples match real status codes.
- [ ] ADRs not marked accepted for unbuilt work.
- [ ] Learning ≠ copy of Implementation.md.
- [ ] Demo works without a paid key (default).
- [ ] Limitations include A-01, A-02, A-06, no client schemas.
- [ ] No new product code.

---

## 8. Learning Review (fill at close-out)

| Question | Answer |
|---|---|
| Why is Implementation.md not enough for a new developer? | |
| Why keep ADRs short? | |
| What must a demo never show (PII, raw provider JSON)? | |

---

## 9. Risks / Watch-outs

- Documenting Phase 16 compose before it exists — label **planned**.
- README that promises `/health/ready` while tests still expect 404.
- Quietly implementing features “so the demo looks complete.”

---

## 10. Explicitly Not Done When Phase 18 Ends

Not done because a README heading exists.

Not done if: setup instructions fail; examples 404; ADRs claim Redis; Q&A says validators scan source text.

Stop and request review. **Original V1 plan ends here.** Phase 19–20 are close-out additions (see those files).
