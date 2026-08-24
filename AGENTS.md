# Agent notes

- `Implementation.md` is the source of truth. Section 1.1 amendments override earlier sentences.
- Work one phase at a time. Do not scaffold future phases.
- Do not change retry limits, schema semantics, privacy behavior, or public contracts without an ADR.
- Current phase: Phase 12 complete (Postgres audit: requests/attempts/validation_failures, Alembic 0001, RECEIVED-before-spend, 3× complete_success fail-closed, HMAC fingerprint, purge; gates green). Next: Phase 13 Idempotency.
