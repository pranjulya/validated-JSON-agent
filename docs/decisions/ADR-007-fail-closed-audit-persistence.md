# ADR-007: Fail-Closed Audit Persistence

## Status
Accepted

## Context
If an audit database is unreachable, returning trusted outputs would create unrecorded operations and violate audit compliance.

## Decision
1. Persist `RECEIVED` row before spending any provider tokens. If this write fails, fail closed immediately.
2. After trusted generation, retry terminal success writes up to 3 times. If all retries fail, return `503 PERSISTENCE_ERROR` and withhold output payload.
