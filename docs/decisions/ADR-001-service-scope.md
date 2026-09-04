# ADR-001: Service Scope and Predefined Versioned Schemas

## Status
Accepted

## Context
Applications needing LLM extraction often build ad-hoc prompt templates or allow arbitrary client JSON schemas. This creates security boundary issues, unpredictable validator behavior, and unversioned breaking changes.

## Decision
The gateway supports only predefined, immutable, versioned schemas registered at application startup (`(schema_name, schema_version)`). Dynamic client-uploaded schemas are out of scope for V1.

## Consequences
- Guaranteed strict type safety and tested business validation.
- Predictable performance, cost envelopes, and security analysis.
- Upgrades to schemas require explicit new version keys (`:v2`).
