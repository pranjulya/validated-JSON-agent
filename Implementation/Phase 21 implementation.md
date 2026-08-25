# Phase 21 — Opening a V2 Charter: Implementation Plan

> **Document role:** Executable Phase 21 plan. **Not in the original §22 list** (V1 ended at Phase 18; 19–20 were already close-out).  
> **Status:** Proposed post-V1 **governance** (Grok, 2026-08-25). Implement only after the human accepts Phase 21 in `Implementation.md`.  
> **Source of truth:** `Implementation.md` §1.1 amendments, §2.2 non-goals, §24 ADR rules, §25.1 (do not change contracts silently).  
> **Depends on:** Phase 20 backlog so the charter points at named rows, not vibes.  
> **Authorship:** Grok. This phase writes **how V2 may start**. It does **not** start V2 product work.

For agentic workers: do not implement Redis, JWT, extra providers, source-grounding, streaming, or `/v2` HTTP. If `src/` appears in the diff, the review fails.

**Hard gate.** Phase 20 said there is no Phase 21 in V1. This file exists only as an optional **process** phase. V1 code and public `/v1` contracts stay frozen unless an ADR in a **later** approved phase says otherwise.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `docs/v2-charter.md` — the only document that may authorize reversing a V1 non-goal.

**Learn:** a numbered “Phase 21” is not a license to expand the product. V2 begins when this charter is filled and a **new** Implementation section is approved — not when someone merges a second adapter.

**Success criteria:**

1. Charter states: `/v1` remains compatible; breaking API changes require `/v2` (§6.6). Schema versions stay independent of API versions.
2. Charter lists **gates** before any V2 code: (a) named backlog id from Phase 20, (b) ADR with alternatives and reversal, (c) amendment row if it conflicts with A-01–A-16, (d) test plan, (e) privacy impact (raw content? new labels?).
3. Charter forbids “while we’re here” edits to retry budgets, money rounding, or issue codes without that ADR.
4. `AGENTS.md` template blurb for a future V2 branch: still one phase at a time; V1 tests must stay green.
5. PR is **docs only**.

---

## 2. In Scope / Out of Scope

**In scope**

- `docs/v2-charter.md` (template + empty “first V2 slice” section, not a picked feature).
- Pointers to §2.2, A-04/A-06/A-09/A-01, ADR-012/013/015.
- A short “how to add an amendment” checklist (copy the A-xx table shape).

**Out of scope**

- Choosing Redis vs JWT vs grounding as “the” V2 — that is a future product decision.
- Implementing `/v2` routes, dual-running adapters, or a feature flag framework.
- Changing V1.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | First V2 slice is **left blank** in the charter (`TBD — human fills`). Agents must not fill it with Redis. | Avoid fake roadmap. |
| D2 | Any reversal of §2.2 is an **amendment**, not a comment in a PR. | §1.1 / §25.1. |
| D3 | V1 `FailureCode` set is frozen for `/v1`. New codes belong to `/v2` or an additive ADR that proves clients can ignore unknown codes. | §6.6. |
| D4 | Retry numbers (2 repairs, 5 calls, 60s) stay until an ADR. | User rule / §25.1. |
| D5 | No Phase 23 implied. Stop after the charter. | |

---

## 4. Files

| File | Contents |
|---|---|
| `docs/v2-charter.md` | Gates + empty first-slice. |
| `docs/v2-amendment-checklist.md` | How to add A-17+. |
| `AGENTS.md` | Only when executing: “V1 frozen; V2 needs charter+ADR.” |

---

## 5. Charter must contain

```text
Purpose of V2 (human one paragraph)
Non-negotiables inherited from V1 (Pydantic SoT, mechanical validators unless A-01 amended, metadata-only default)
Compatibility: /v1 frozen
Required artifacts per slice: ADR, tests, privacy, rollback
Explicitly not in V2 until listed: (paste §2.2)
First slice: TBD
```

---

## 6. Step-by-Step

1. Confirm human accepted Phase 21 in Implementation.md.
2. Write charter + amendment checklist.
3. Link from Phase 20 backlog (“blocked on charter”).
4. Diff review: no `src/`.
5. Stop.

---

## 7. Verification Checklist

- [ ] Charter exists and forbids silent contract changes.
- [ ] First slice is TBD, not a hidden Redis spec.
- [ ] `/v1` freeze is explicit.
- [ ] No product code.

---

## 8. Explicitly Not Done

Not done because a file is named `v2`.

Not done if this PR merges an adapter, limiter store, or `/v2` router.

**Do not implement a product Phase 21.**
