# ADR-015 — Auth and Limits (Phase 15)

## Context

Phase 15 hardens static bearer auth (A-05/FR-024) without adding JWT/OIDC.

## Decision

- Static API keys; production rejects placeholder/short keys.
- Optional allowlist `GATEWAY_SCHEMA_ALLOWLIST` limits which `schema:version` a key may call (403 FORBIDDEN otherwise, open by default).
- `/metrics` unauthenticated in dev, gated in production by `GATEWAY_METRICS_TOKEN`.
- Rate/concurrency per process; no Redis (A-06); document multi-instance math.

## Consequences

- AuthN (401) vs AuthZ (403) separated.
- No shared limiter in V1 — ops must size together.
