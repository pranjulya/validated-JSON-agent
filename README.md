# Structured Output Gateway

An HTTP gateway that turns LLM output into data your systems can trust. Every response is parsed
strictly, validated against a versioned Pydantic schema and its business rules, repaired with bounded
and reason-aware retries, and audited with metadata only, before anything reaches a caller.

[![CI](https://github.com/pranjulya/validated-JSON-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/pranjulya/validated-JSON-agent/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Pydantic v2](https://img.shields.io/badge/Pydantic-v2-e92063)
![mypy](https://img.shields.io/badge/mypy-checked-blue)
![Coverage 85%](https://img.shields.io/badge/coverage-85%25-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

> Provider structured output improves reliability. Pydantic defines the application contract.
> Business validation defines domain trust.

**Core invariant:** no caller receives model-generated data unless the exact requested schema version
and its business rules have validated, and the audit record has been committed.

## The problem

LLMs produce probabilistic text, and business systems need deterministic contracts. Raw "JSON mode"
output fails in four common ways:

1. **Schema drift.** Missing required fields, wrong types, invalid enum values, invented attributes.
2. **Valid JSON, wrong facts.** Invoice line items that do not add up to the total.
3. **Blind retries.** `try/except` loops that resend the same prompt, burning tokens and latency.
4. **Privacy leaks.** Raw prompts containing customer PII end up in logs.

## How it works

```mermaid
flowchart TD
    C[Client request] --> E[API edge<br/>Bearer key allowlist · size and deadline limits]
    E --> R[Versioned schema registry<br/>immutable versions · provider-safe projection]
    R --> A1[(Audit: RECEIVED<br/>committed before any spend)]
    A1 --> P[Prompt builder<br/>untrusted input in delimited XML]
    P --> L[Provider adapter<br/>OpenAI structured output · offline demo provider]
    L --> V{Validation layers}
    V -->|valid| A2[(Audit: SUCCEEDED)] --> OK[200: trusted JSON]
    V -->|repairable and budget left| RP[Repair prompt<br/>safe issue codes only]
    RP --> L
    V -->|no progress or budget spent| F[Typed error envelope]
```

| Layer | Check | Failure code |
|---|---|---|
| 0. Provider constraint | `response_format={"type": "json_schema"}` from a provider-safe projection | — |
| 1. Strict parser | Exactly one JSON object, no markdown fences, no trailing text | `JSON_PARSE_ERROR` |
| 2. Pydantic v2 | Strict types, bounds, normalization, `extra="forbid"` | `SCHEMA_VALIDATION_ERROR` |
| 3. Business rules | Deterministic cross-field checks, e.g. `Decimal` invoice arithmetic | `BUSINESS_VALIDATION_ERROR` |

**Repair is bounded and reason-aware.** Provider retries (timeouts, 429s, with jittered exponential
backoff) are counted separately from validation repairs. The repair prompt carries only sanitized
issue codes and field paths. If the model repeats the same failure, a SHA-256 fingerprint of
(canonical output + sorted issue codes) stops the loop early.

Three schemas ship in V1:

- `customer_profile:v1`: identity extraction with email syntax and age bounds.
- `invoice_extraction:v1`: line items with `Decimal` cross-field arithmetic.
- `support_ticket:v1`: triage, with mandatory escalation for security issues.

## See it work (no API key)

With `OPENAI_API_KEY` empty, the gateway uses a built-in offline `DemoProvider`. It is regex-based,
**not an LLM**, but the whole parse → validate → repair → audit pipeline runs for real.

```bash
uv sync --all-extras
cp .env.example .env
uv run uvicorn structured_output_gateway.main:app --port 8000
```

```bash
curl -s -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer sk-gateway-demo-key-12345" \
  -H "Content-Type: application/json" \
  -d '{
    "schema_name": "invoice_extraction",
    "schema_version": "1",
    "input": "Invoice INV-9021 issued on 2026-08-20 in USD. Items: 3x Cloud Server at $40.00 each ($120.00), 1x Setup Fee at $50.00 ($50.00). Subtotal $170.00, Tax $17.00, Total $187.00."
  }'
```

```json
{
  "request_id": "req_b67f7d3c0afb4526",
  "schema_name": "invoice_extraction",
  "schema_version": "1",
  "status": "success",
  "data": {
    "invoice_number": "INV-9021",
    "invoice_date": "2026-08-20",
    "currency": "USD",
    "line_items": [
      { "description": "Cloud Server", "quantity": "3", "unit_price": "40.00", "line_total": "120.00" },
      { "description": "Setup Fee", "quantity": "1", "unit_price": "50.00", "line_total": "50.00" }
    ],
    "subtotal": "170.00",
    "tax": "17.00",
    "total": "187.00"
  },
  "metadata": {
    "logical_attempts": 1,
    "provider_calls": 1,
    "validation_retries": 0,
    "provider_retries": 0,
    "repaired": false
  }
}
```

`uv run python demo.py` runs a scripted terminal walkthrough: first-shot success, self-repair of a
wrong invoice total, input isolation against prompt injection, and schema discovery.

## Quickstart

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/pranjulya/validated-JSON-agent.git
cd validated-JSON-agent
uv sync --all-extras
cp .env.example .env
uv run uvicorn structured_output_gateway.main:app --host 127.0.0.1 --port 8000 --reload
```

| Setting | Default | Notes |
|---|---|---|
| `OPENAI_API_KEY` / `PROVIDER_MODE` | empty / `auto` | `auto` calls OpenAI only when a real key is set; otherwise it uses the demo provider |
| `DATABASE_URL` | `sqlite+aiosqlite:///./gateway.db` | Or `postgresql+asyncpg://user:pass@host:5432/db` |
| `API_KEYS` | two demo keys | Comma-separated Bearer allowlist |
| `APP_ENV=production` | — | The server refuses to start with the demo API keys or demo encryption key |

Health checks: `GET /health/live` and `GET /health/ready`. Readiness checks the schema registry and
pings the audit database, and never calls the LLM provider. Swagger UI is at
`http://127.0.0.1:8000/docs`.

## API

All `/v1/*` endpoints require `Authorization: Bearer <API_KEY>`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/generations` | Generate validated output for `schema_name` + `schema_version`. Supports `Idempotency-Key` |
| `GET` | `/v1/schemas` | List callable schemas, versions and lifecycle |
| `GET` | `/v1/schemas/{name}/versions/{version}` | Public JSON Schema for one version |
| `GET` | `/metrics` | Prometheus metrics |

Idempotent replays return the original response. Cached responses are encrypted with AES-256-GCM and
scoped to the client.

When no trusted result can be produced within the retry and cost bounds, the gateway returns a typed
error with no stack trace and no input text:

```json
{
  "error": {
    "code": "VALIDATION_RETRY_EXHAUSTED",
    "message": "The service could not produce trusted output matching the requested schema and business rules.",
    "request_id": "req_01J6ABCDEF123456",
    "retryable": false,
    "details": [
      {
        "code": "INVOICE_TOTAL_MISMATCH",
        "path": "total",
        "message": "Expected total (245.90) must equal subtotal (200.00) + tax (45.90)."
      }
    ]
  }
}
```

## Failure taxonomy

| Code | Layer | Disposition | HTTP |
|---|---|---|:---:|
| `AUTHENTICATION_FAILED` | Edge | Stop | 401 |
| `PAYLOAD_TOO_LARGE` | Edge | Stop (100 KiB default) | 413 |
| `SCHEMA_NOT_FOUND` | Registry | Stop | 404 |
| `SCHEMA_VERSION_DISABLED` | Registry | Stop | 409 |
| `PROVIDER_RATE_LIMIT` | Provider | Provider retry with jittered backoff | 503 |
| `PROVIDER_TIMEOUT` | Provider | Retry within the remaining deadline | 504 |
| `PROVIDER_REFUSAL` | Provider | Stop | 422 |
| `JSON_PARSE_ERROR` · `SCHEMA_VALIDATION_ERROR` · `BUSINESS_VALIDATION_ERROR` | Pipeline | Validation repair, then `VALIDATION_RETRY_EXHAUSTED` | 422 |
| `DEADLINE_EXCEEDED` | Orchestrator | Stop (60 s default) | 504 |
| `PERSISTENCE_ERROR` | Audit | Fail closed: no data is returned without a committed audit record | 503 |

## Key engineering decisions

| Decision | Record |
|---|---|
| Provider-native structured output helps, but the gateway's own validation is the final trust boundary | [ADR-003](docs/decisions/ADR-003-provider-constraint-and-final-trust.md) |
| Provider retries and validation repairs are separate budgets | [ADR-004](docs/decisions/ADR-004-retry-domains-separation.md) |
| Audit stores metadata only: latencies, token counts, issue codes, input fingerprints | [ADR-006](docs/decisions/ADR-006-persistence-privacy-metadata-only.md) |
| Audit persistence fails closed | [ADR-007](docs/decisions/ADR-007-fail-closed-audit-persistence.md) |
| Cached idempotency payloads are encrypted | [ADR-008](docs/decisions/ADR-008-idempotency-payload-encryption.md) |
| Schema versions are immutable | [ADR-009](docs/decisions/ADR-009-immutable-schema-versioning.md) |
| Business rules are mechanical code, not LLM judgment | [ADR-013](docs/decisions/ADR-013-mechanical-business-validators.md) |
| No automatic fallback to another provider | [ADR-012](docs/decisions/ADR-012-no-automatic-cross-provider-fallback.md) |

All 15 records are in [`docs/decisions/`](docs/decisions/).

## Quality

```bash
uv run pytest --cov=structured_output_gateway   # 61 passed, about 85% line coverage
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy src tests
```

Tests are deterministic. They use scripted mock providers and an in-memory or SQLite repository, and
include a SQL repository integration suite.

## Project layout

```text
src/structured_output_gateway/
  main.py, config.py        app factory and typed settings
  domain/                   types, failure taxonomy, retry/repair policies, schema registry
    schemas/                Pydantic v2 contracts (customer_profile, invoice_extraction, support_ticket)
    validators/             mechanical business validators per schema
  application/              strict parser, prompt builder, generation orchestrator
  ports/                    provider, repository, clock and telemetry interfaces
  infrastructure/
    providers/              OpenAI adapter, resilience wrapper, demo and mock providers
    persistence/            in-memory and SQLAlchemy audit repositories, AES-GCM encryption
    observability/          Prometheus metrics and structured JSON logging
  api/                      routes, auth, error envelope
tests/unit, tests/integration
docs/architecture.md, docs/decisions/   architecture deep-dive and 15 ADRs
demo.py                     scripted terminal walkthrough
```

## Docker

```bash
docker compose up --build -d
curl http://localhost:8000/health/ready
```

The compose stack runs the gateway with PostgreSQL 16 and publishes host ports `8000` and `5432`.
Stop any local Postgres on `5432` first.

## Limitations

- **The demo provider is not an LLM.** It shows the pipeline, not model quality. Set `OPENAI_API_KEY` for real extraction.
- **`demo.py` scenarios are scripted.** The prompt-injection scene shows input isolation and validation, not that a real model resists injection.
- **No inbound rate limiting.** Authentication uses a static Bearer allowlist, and request size and deadline are bounded, but per-client request rates are not limited.
- **One provider.** Only the OpenAI adapter is implemented, behind a provider port.

## License

Created by **Pranjulya Bajpai**. Released under the [MIT License](LICENSE).
