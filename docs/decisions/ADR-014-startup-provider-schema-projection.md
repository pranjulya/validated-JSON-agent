# ADR-014: Fail-Fast Startup Provider Schema Projection

## Status
Accepted

## Context
Sending unsupported JSON Schema keywords to LLM structured output APIs results in runtime 400 Bad Request errors during live customer traffic.

## Decision
All registered Pydantic schemas are projected onto the provider-safe JSON Schema subset at application startup. If any projection fails, application startup halts immediately.
