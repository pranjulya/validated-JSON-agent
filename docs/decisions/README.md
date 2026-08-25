# Decisions

Scale is V1 docs — only shipped, accepted decisions. `Implementation.md` (esp. §22) and §24 template are source of truth; these are the record that code exists.

| ADR | Title | Status |
|-----|-------|--------|
| ADR-008 | Idempotency replay (24 failure codes) | Accepted |
| ADR-015 | Auth & limits (static keys, FORBIDDEN, per-process) | Accepted |

Not separately ADR'd but implemented: schema registry lifecycle & `latest_version`, failure taxonomy §12, retry-domain separation (5 calls / 3 logical / 2 retries / 60s, A-07), canonical decimal/Date/enum handling (§4), provider-safe projection (A-03/A-14), observability content-free (§16/FR-018), persistence `RECEIVED`-before-spend & fail-closed (A-02/FR-025), idempotency coalescing & TTL-deletion, observability readiness without LLM probe (A-11). Each is covered by `Implementation.md` §1.1 (A-01–A-11) and exercised by tests.

Unshipped: multi-instance shared limiter, JWT/OIDC, key rotation, Kubernetes, multi-provider fallback, source-grounding validators (A-01). No fake “accepted” ADR for Redis.
