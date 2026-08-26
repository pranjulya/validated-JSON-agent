# V2 charter (gate before any V2 code)

**V1 is frozen.** No `src/` product code in this PR. This document says **how** V2 may begin — it does not begin V2.

## Purpose of V2 (human fills)

> ________  — one paragraph. If you cannot state the V2 purpose, stop. Do not pick a feature to justify the version.

## Non-negotiables inherited from V1

- Pydantic is the source of truth (A-03/ADR-002).
- Mechanical validators only unless **A-01** is amended via ADR-013 (A-01/ADR-013).
- Metadata-only durable audit by default; raw content only under a separate opt-in + retention/TTL/audit (§15.5/ADR-006).
- No arbitrary client-provided schemas, prompts, models, or temperatures (ADR-001).

## Compatibility: `/v1` is frozen

- `GET /v1/*` and `POST /v1/generations` request/response shapes under `/v1` remain **additive** (§6.6/§4.4). Breaking transport requires `/v2`.
- `FailureCode` set and 24-code taxonomy are frozen for `/v1`; new terminal codes need ADR-016-style proof that `/v1` clients can ignore them (or belong to `/v2`).
- Schema versions are independent of API versions; `latest_version` = highest numeric among non-disabled (A-08/ADR-009).

## Gates before any V2 slice may merge

1. **Named backlog row** from `docs/v2-backlog.md` (e.g. `BG-04` / `DF-01`).
2. **ADR** with context, decision, alternatives, consequences, migration, and rollback (see `Implementation.md` §24).
3. **Amendment row** (new `A-xx`) if it conflicts with `A-01`..`A-16` — e.g. A-04/A-06/A-09/A-01 (§1.1: amendment overrides spec; §25.1: do not silently change contracts).
4. **Test plan** (unit + contract + `provider`/`postgres`/`slow` markers + privacy/redaction).
5. **Privacy impact** (raw content? new metric labels without high-cardinality? new secret material?).
6. Retry budgets (`2` repairs, `5` calls, `60s` cap `120s`), money `ROUND_HALF_UP`, and issue codes **do not change** without that ADR (§13/§11/§12).

## Explicitly not in V2 until listed (paste of §2.2)

All `docs/v2-backlog.md` rows — client schemas, dynamic validators, UI, tools/agents/workflows, OCR, prompt platform, streaming, fine-tuning, K8s/IAM, multi-provider fallback (A-04), Redis quota (A-06), key rotation (A-09), source-grounding factual guarantees (A-01) — stay `wontfix-v1` until a slice above approves them.

## First V2 slice

> **TBD — human fills.** Agents must not fill this with Redis/JWT/grounding. First real slice needs its own `Implementation.md` section.

## References

`Implementation.md` §1.1/§2.2/§6.6/§24/§25.1; amendments A-01/A-04/A-06/A-09 (and A-16); ADRs `ADR-012`/`ADR-013`/`ADR-015`/`ADR-008`; DoD `docs/v1-definition-of-done.md`; backlog `docs/v2-backlog.md`; handoff `docs/handoff.md`.
