# ADR-009: Immutable Schema Versioning and Lifecycle

## Status
Accepted

## Context
Evolving JSON schemas in production must not silently break existing client integrations.

## Decision
Released schema versions are strictly immutable. Lifecycle states are `active`, `deprecated`, and `disabled`. `latest_version` resolves to the highest numeric version string among non-disabled versions.
