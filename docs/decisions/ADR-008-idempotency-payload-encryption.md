# ADR-008: AES-256-GCM Idempotency Payload Encryption

## Status
Accepted

## Context
Idempotent request replays require caching responses, which may contain sensitive customer data.

## Decision
Encrypt short-lived cached response payloads with AES-256-GCM using an environment-injected 256-bit key and enforce a strict 24-hour TTL expiration.
