# ADR-004: Strict Separation of Retry Domains

## Status
Accepted

## Context
Treating network rate limits/timeouts and schema validation errors identically in a single retry counter obscures observability and leads to retry storms.

## Decision
Maintain two distinct, observable retry domains:
1. **Provider Resilience Retry**: Transient network/rate limit issues (max 2 retries with exponential backoff & jitter).
2. **Validation Repair**: Model output defects (max 2 repairs with sanitized failure feedback).
Shared global budget: max 5 provider calls, 60s wall-clock deadline.
