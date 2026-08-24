# Phase 20 — Post-V1 Backlog and Handoff: Implementation Plan

> **Document role:** Executable Phase 20 plan. **This phase is not in the original §22 list** (ended at Phase 18). It is **documentation of what V1 will not do**.  
> **Status:** Proposed close-out (Grok, 2026-08-24). Implement only after the human accepts Phase 20 in `Implementation.md`.  
> **Source of truth:** `Implementation.md` §2.2 Non-Goals, A-01–A-16, ADR-012 (no cross-provider fallback), ADR candidates that stayed `proposed`.  
> **Depends on:** Phase 18–19 so the backlog does not contradict the README or DoD.  
> **Authorship:** Grok. **Zero product code.** A backlog item is not permission to build it.

For agentic workers: do not implement Redis, JWT, extra providers, source-grounding, streaming, or client-uploaded schemas “from the backlog.” Writing the list is the phase.

**Hard gate.** If a backlog item would change retry limits, schema semantics, or privacy, it requires an ADR **in a future V2 phase**, not a sneaky commit here.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `docs/v2-backlog.md` + `docs/handoff.md`.

**Learn:** V1 constraints are product decisions. “Later” without a ticket becomes never; this ledger is the opposite of silent scope creep.

**Success criteria:**

1. Every §2.2 non-goal appears as a row: `wontfix-v1`, why, what a V2 ADR would have to settle, **do not implement in this repo until then**.
2. Extra rows for known sequels that are *not* non-goals but were deferred: shared limiter (A-06), idempotency key rotation (A-09), `/metrics` internet exposure, diagnostic content store (ADR), HTTP-date Retry-After, per-client allowlists if Phase 15 skipped them, `CANCELLED` code if disconnect mapping is still implicit.
3. `docs/handoff.md`: how to run, where secrets live, which tests are default vs `provider`/`postgres`/`slow`, who may merge schema versions (immutability).
4. No new runtime files under `src/`.
5. README links “V1 non-goals / V2” to this doc so sales-pitch README cannot contradict it.

---

## 2. In Scope / Out of Scope

**In scope**

- Backlog markdown.
- Handoff markdown.
- Optional `Learning/interview` pointer to “what would you add in V2 and what would break?”
- Cross-links to ADRs.

**Out of scope**

- Implementing any backlog row.
- Kubernetes manifests “for completeness.”
- Changing V1 public contracts.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Each row: `id`, `title`, `v1_status` (`non-goal` \| `deferred`), `blocked_on` (ADR id or amendment), `risk_if_done_anyway`. | |
| D2 | Do **not** prioritize with T-shirt sizes that imply a roadmap commitment. Order = §2.2 then deferred ops. | Avoid fake roadmap. |
| D3 | Source-grounding is `non-goal` citing A-01 / ADR-013, not “P1 after launch.” | |
| D4 | Cross-provider fallback is `non-goal` citing A-04 / ADR-012. | |
| D5 | Phase 20 PR CI is docs-only; if `src/` appears in the diff, fail the review. | |

---

## 4. Files

| File | Contents |
|---|---|
| `docs/v2-backlog.md` | Ledger. |
| `docs/handoff.md` | Operator/developer handoff. |
| `README.md` | Link only (if Phase 18 already merged, one paragraph). |
| `AGENTS.md` | V1 complete; do not start V2 without a new Implementation section. |

---

## 5. Seed backlog rows (must appear)

From §2.2 / amendments:

- Client-uploaded JSON Schema  
- Dynamic client validators  
- Schema designer UI  
- Multi-provider + automatic fallback  
- Streaming partial objects  
- Tools/agents/workflows  
- OCR  
- Prompt-management platform  
- Raw content persistence by default  
- Fine-tuning  
- Kubernetes / multi-region / enterprise IAM  
- JWT/OIDC  
- Redis shared limiter  
- Idempotency key rotation  
- Factual/source-grounding guarantees  

Deferred (only if not `met` in Phase 19):

- `/health/ready`  
- AES-GCM idempotency  
- OTel/Prometheus  
- Optional schema allowlist  
- Image SBOM/Trivy  

---

## 6. Step-by-Step

1. Confirm Phase 20 is approved in Implementation.md.
2. Author backlog from §2.2 (do not skip rows).
3. Add deferred gaps from Phase 19 matrix.
4. Handoff: env vars, markers, freeze rule for released schema versions.
5. Link from README.
6. Review diff: documentation only.
7. Stop. **There is no Phase 21 in V1.**

---

## 7. Verification Checklist

- [ ] All §2.2 non-goals listed.
- [ ] No `src/` changes.
- [ ] Handoff names `provider` / `postgres` / `slow` markers.
- [ ] A-01, A-04, A-06, A-09 called out.
- [ ] AGENTS.md does not say “next: implement Redis.”

---

## 8. Learning Review (fill at close-out)

| Question | Answer |
|---|---|
| Why write a backlog you will not build? | |
| What breaks if someone adds a second provider without an ADR? | |
| Why is source-grounding a product change, not a validator tweak? | |

---

## 9. Explicitly Not Done

Not done because a bullet list of “TODO: Kubernetes” exists in a scratch file.

Not done if this phase merges a Redis client, a second adapter, or a grounding issue code.

**V1 ends.** Further work needs a new approved section in `Implementation.md`.
