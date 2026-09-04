# ADR-006: Metadata-Only Privacy & Persistence

## Status
Accepted

## Context
Storing full prompt and output payloads in audit databases poses significant compliance, GDPR, and security leak risks.

## Decision
Default durable audit tables and log sinks store metadata only (latencies, token counts, error codes, attempt counts, and HMAC/SHA-256 digests). Raw prompts and payloads are never stored.
