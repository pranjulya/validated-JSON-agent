# ADR-003: Layered Validation Principle

## Status
Accepted

## Context
Provider-native structured outputs (e.g. OpenAI `strict: true`) guarantee token-level schema compliance but do not validate cross-field business invariants or arithmetic consistency.

## Decision
Provider constraints guide generation, but Pydantic defines the application contract and mechanical business validators define domain trust. Output is serialized canonically only after all layers pass.
