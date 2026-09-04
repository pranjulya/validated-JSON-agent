# ADR-011: Readiness Probe Isolation from Upstream LLM

## Status
Accepted

## Context
Probing third-party LLM APIs during `/health/ready` checks causes cascading gateway pod restarts and false-positive service unavailability during external provider incidents.

## Decision
`/health/ready` validates only local dependencies (registry state, schema projections, local database). Upstream provider status is monitored via metrics and error rates.
