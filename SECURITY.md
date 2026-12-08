# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.0.x   | :white_check_mark: |

## Security Architecture & Threat Model

The **Structured Output Gateway** is designed with a defense-in-depth security model:
1. **Prompt Injection Containment**: All user inputs are encapsulated inside `<source_text>` delimiters with strict system instructions forbidding instruction overrides.
2. **Deterministic Output Trust**: Model output is never trusted directly. All payloads must pass strict JSON syntax parsing, Pydantic v2 type validation (`extra="forbid"`), and mechanical business rules.
3. **Data Protection & PII Scrubbing**: Raw prompts and LLM completions are never written to disk or logs by default. Only cryptographic SHA-256 digests and audit metadata are retained.
4. **Encrypted Replay Payloads**: Cached idempotency responses are encrypted using AES-256-GCM.

## Reporting a Vulnerability

If you discover a security vulnerability, please do not open a public GitHub issue. Report it privately to the maintainers through GitHub Security Advisories: https://github.com/pranjulya/validated-JSON-agent/security/advisories/new

That form is visible only to the repository maintainers.
