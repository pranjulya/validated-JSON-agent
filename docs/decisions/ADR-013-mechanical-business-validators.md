# ADR-013: Mechanical Business Validators (No Source-Grounding)

## Status
Accepted

## Context
Attempting to prove factual presence of fields in free text using fuzzy substring or semantic LLM evaluators introduces non-deterministic, flaky validation boundaries.

## Decision
V1 business validators enforce only deterministic, mechanical domain rules (e.g. `Decimal` arithmetic for invoice totals, priority classifications). Source-grounding and factual presence checks are out of scope.
