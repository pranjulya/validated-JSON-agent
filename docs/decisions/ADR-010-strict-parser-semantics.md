# ADR-010: Strict Response Parser Semantics

## Status
Accepted

## Context
Fuzzy or heuristic JSON extraction (e.g. regex scraping from arbitrary prose) masks provider hallucinations and introduces unpredictable parsing behavior.

## Decision
Enforce strict parser semantics: require exactly one top-level JSON object. Reject multiple objects, arrays, and unstructured prose.
