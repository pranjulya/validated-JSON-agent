# ADR-008 — Idempotency Replay (Phase 13)

## Context

Implementation.md §12 lists 23 failure codes; §14.7 specifies `IDEMPOTENCY_CONFLICT` (409) and a 24-hour encrypted replay scoped by client + endpoint. Phase 13 implements that behavior.

## Decision

Add exactly one new `FailureCode.IDEMPOTENCY_CONFLICT` (api, never, 409, "Idempotency key reused with a different request.", retryable false). Use AES-256-GCM with a single 32-byte env key (`IDEMPOTENCY_ENCRYPTION_KEY`), AAD bound to `client_id || 0x1f || request_hash`, 24-hour TTL, no key rotation in V1. The taxonomy now has 24 codes.

## Consequences

- Catalog tests updated to 24 entries and ADR-008 cited.
- No other new codes (e.g., `CANCELLED`) introduced.
- Replay does not log raw keys or bodies.
- Unique constraint `(client_id, endpoint, idempotency_key_hash)` enforces per-client coalescing.

## Alternatives

- Keep 23 codes and omit `IDEMPOTENCY_CONFLICT` — rejected; breaks §14.7 contract.
- Per-client plaintext replay store — rejected for privacy; AES-GCM required by A-09/§17.3.
