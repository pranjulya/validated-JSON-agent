# ADR-002: Pydantic v2 as Single Source of Schema Truth

## Status
Accepted

## Context
Maintaining JSON schema definitions in raw JSON/YAML separately from Python domain models leads to contract drift, missed validations, and redundant maintenance.

## Decision
Authoritative Pydantic v2 models define schema contracts. Public discovery schemas and provider-safe structured output projections are dynamically generated from these models at startup.

## Consequences
- Single point of maintenance for typing, constraints, and serialization.
- Startup fails fast if a model cannot project to the provider-safe subset.
