# ADR-012: No Automatic Cross-Provider Fallback in V1

## Status
Accepted

## Context
Automatically failing over across different LLM providers (e.g. OpenAI to Anthropic) during transient errors introduces model capability mismatches, prompt drift, and privacy compliance discrepancies.

## Decision
Disable cross-provider auto-fallback in V1. Handle transient errors within the configured provider adapter using bounded jittered retries.
