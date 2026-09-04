# ADR-005: Narrow Provider Port Abstraction

## Status
Accepted

## Context
Speculative multi-provider frameworks introduce premature complexity and maintenance burdens.

## Decision
Implement a single OpenAI-compatible structured output adapter in V1 behind a narrow `LLMProviderPort` abstraction.
