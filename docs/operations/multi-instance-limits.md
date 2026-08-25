# Multi-Instance Rate / Concurrency Limits — Phase 15 (A-06)

V1 rate and concurrency limits are **per process**. There is no shared Redis/quota store.

## Math

- 1 process with `GATEWAY_RATE_LIMIT_PER_MINUTE=60` and `GATEWAY_MAX_CONCURRENCY=8`.
- **N=3 replicas** ⇒ cluster-wide **180/min** and **24 concurrent** generations.
- Operators size instance count and per-process limits together.

## Guidance

- Set per-process limits as `desired_cluster_limit / replicas`.
- Redis is out of V1 by design (ADR-015). Future ADR can introduce a shared store.
- Document expected QPS in runbooks; alert on 429 spikes.
