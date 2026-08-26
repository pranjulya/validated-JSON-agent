# Post-V1 backlog (ledger, not a roadmap)

**Rule:** A row here is not permission to build it. Until a future phase in `Implementation.md` (and an ADR/amendment for any A-xx conflict) approves a row, it remains `wontfix-v1`. No `src/` product code in this PR (Phase 20 docs-only).

Columns: `id | title | v1_status | why not in V1 | blocked_on | risk if done without ADR`.

## §2.2 non-goals (full list, order = spec)

| id | title | v1_status | why | blocked_on | risk if done anyway |
|---|---|---|---|---|---|
| BG-01 | Client-uploaded JSON Schema / arbitrary model | non-goal | Security + compatibility + learning scope; V1 has 3 predefined versioned schemas | ADR-001/009 | Exposing raw prompts; bypassing provider-safe projection; breaking immutability |
| BG-02 | Dynamic client validators (client-supplied Python/rules) | non-goal | Code execution / trust boundary | ADR-013 | Cross-tenant RCE; PII leaks into logs |
| BG-03 | Schema designer / administration UI | non-goal | Out of gateway scope | — | Drags platform debt into a reliability gateway |
| BG-04 | Multi-provider + automatic cross-provider fallback | non-goal | Semantic/privacy/retry drift | A-04, ADR-012 | Silent model switch; token leakage across vendors; double spend; metrics lies |
| BG-05 | Streaming partial structured objects | non-goal | No trusted partial; validation is post-complete | ADR-003 | Clients consume unvalidated partials |
| BG-06 | Tools / agents / multi-step workflows | non-goal | Not an agent platform | §2.2 | Scope sprawl; undefined error semantics |
| BG-07 | OCR (document image → text) | non-goal | Input is already text | §2.2 | New failure domain in extraction |
| BG-08 | Prompt-management platform | non-goal | Gateway owns trusted templates | §2.2 | Client-injected system prompts ⇒ injection bypass |
| BG-09 | Raw content persistence by default | non-goal | Privacy (A-06/ADR-006); metadata-only durable | ADR-006, §17.3 | Stores email/invoice PII without retention/TTL/audit |
| BG-10 | Model fine-tuning | non-goal | Not V1's layer | §2.2 | Couples deploys to model training |
| BG-11 | Kubernetes / multi-region active-active / enterprise IAM | non-goal | Deploy/runtime out-of-scope; static keys only (A-05) | ADR-015 | Key material sprawl; IAM not designed for in this layer |
| BG-12 | JWT / OIDC | non-goal | Static bearer only in V1 | A-05, ADR-015 | Token minting/mis-issuance; adds identity provider |
| BG-13 | Redis shared limiter / quota store | non-goal | Per-process limiter (A-06) | A-06, ADR-015, `docs/operations/multi-instance-limits.md` | Distributed quota + Redis SPOF; backpressure elsewhere |
| BG-14 | Idempotency key rotation | deferred | Single env key (A-09), no rotation in V1 | A-09, ADR-008 | Mid-flight re-encrypt, TTL math |
| BG-15 | Factual / source-grounding guarantees | non-goal | Mechanical validators only (A-01) | A-01, ADR-013 | Fuzzy grounding validators; false trust |

Plus §2.2 siblings carried by BG: client-chosen model/temperature/prompts/credentials (forbidden), live currency catalog (out), guaranteeing factual correctness from mechanical rules (out). Treat each as the same row's scope.

## Deferred sequels (not §2.2 non-goals, but not yet shipped as `met`)

Only listed if relevant after DoD (`docs/v1-definition-of-done.md`):

| id | title | v1_status | why deferred | blocked_on | risk |
|---|---|---|---|---|---|
| DF-01 | Shared limiter (Redis / quota) | deferred | A-06 per-process; will need ADR + stores | A-06, ADR-015 | See BG-13 |
| DF-02 | Diagnostic content store (optional TTL-encrypted raw I/O) | deferred | Requires ADR + encryption/audit/redaction/TTL policy | §15.5, ADR-006 | Privacy exposure if mis-configured |
| DF-03 | HTTP-date `Retry-After` (beyond integer seconds) | deferred | Integer seconds only in V1 | §13.3 | Date parsing variance |
| DF-04 | Per-client schema allowlists (if not fully deployed) | — | Already shipped as metadata filter (`GATEWAY_SCHEMA_ALLOWLIST`) | ADR-015 | Overfilter → 403 mystery |
| DF-05 | `CANCELLED` / explicit client-disconnect code | non-goal | Implicit via fail-closed; no extra `FailureCode` in V1 | §12 | New code changes HTTP contract |
| DF-06 | Hosted Grafana/Tempo; image SBOM/Trivy reporting | deferred | Docs-only (alerts/dashboards placeholders; compose smoke) | `docs/operations/*`, `Dockerfile` | Empty dashboard as “done” |
| DF-07 | `/health/ready` already shipped; no new entry | — | — | — | — |
| DF-08 | AES-GCM idempotency / OTel-Prom already shipped | — | — | — | — |

## What Phase 20 does not do

- Does not prioritize with T-shirt sizes (Phase 20 D2).
- Does not add a provider, Redis, JWT, a grounding issue code, or a `/v2` route.
- Any change to retry budgets / schema semantics / privacy needs an ADR in a future approved section of `Implementation.md`.

**Original V1 sequence ends here. Phase 21 would be opening a V2 charter (separate plan).**
