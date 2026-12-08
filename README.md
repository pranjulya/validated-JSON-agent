# 🛡️ Resilient Structured Output Gateway

[![CI Pipeline](https://github.com/pranjulya/validated-JSON-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/pranjulya/validated-JSON-agent/actions)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/release/python-3120/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Pydantic v2](https://img.shields.io/badge/Pydantic-v2.8+-e92063.svg?logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![Code Style: Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![Type Checked: Mypy](https://img.shields.io/badge/type%20checked-mypy-blue.svg)](https://mypy-lang.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> **Enterprise-grade, zero-trust HTTP gateway bridging probabilistic Large Language Models with deterministic software contracts through multi-layer validation, reason-aware repair loops, and metadata-only audit logging.**

---

## 📌 Executive Summary & Problem Statement

Large Language Models (LLMs) generate **probabilistic text**. Business applications require **deterministic, validated contracts**.

In production systems, relying on raw JSON outputs from LLMs fails catastrophically due to:
1. **Schema Drift & Hallucinations**: Missing required fields, type coercions, invalid enum values, or extra hallucinated attributes.
2. **Domain Invariant Violations**: Syntactically valid JSON violating business rules (e.g., invoice line items that do not sum to the total).
3. **Flawed Error Handling**: Blind `try/catch` retry loops that waste tokens, burn latency budgets, and amplify outage blast radiuses.
4. **Privacy Leaks**: Accidental ingestion and logging of raw sensitive customer PII into logs and telemetry backends.

The **Structured Output Gateway** solves this by enforcing an uncompromising architectural principle:

```
┌────────────────────────────────────────────────────────┐
│  Provider structured output improves reliability.      │
│  Pydantic defines the application contract.            │
│  Business validation defines domain trust.             │
└────────────────────────────────────────────────────────┘
```

**Core Invariant:** *No downstream system receives model-generated data from this gateway unless the exact requested schema version and its domain business rules have validated successfully, and the audit metadata is durably committed.*

---

## 🏛️ System Architecture & Trust Boundaries

```
                             [ Untrusted Client Request ]
                                          │
                                          ▼
                      ┌───────────────────────────────────────┐
                      │    API Edge / Authentication Guard    │
                      │  - Static Bearer Token Allowlist      │
                      │  - Per-Process Rate & Concurrency Lim │
                      │  - Request Size & Deadline Bounds     │
                      └──────────────────┬────────────────────┘
                                         │ Validated Command
                                         ▼
                      ┌───────────────────────────────────────┐
                      │    Versioned Schema Registry          │
                      │  - Immutable Schema Definitions       │
                      │  - Provider-Safe Schema Projector     │
                      └──────────────────┬────────────────────┘
                                         │
                                         ▼
                      ┌───────────────────────────────────────┐
                      │  Durable Audit (Fail-Closed Pattern)  │
                      │  - Record RECEIVED state before spend │
                      └──────────────────┬────────────────────┘
                                         │
                    ┌────────────────────┴────────────────────┐
                    ▼                                         ▼
     ┌─────────────────────────────┐           ┌─────────────────────────────┐
     │   Initial Prompt Builder    │ ◄──────── │ Reason-Aware Repair Engine  │
     │  - Strict XML Delimiters    │   Retry   │ - Safe Path Issue Feedback  │
     │  - Prompt Injection Defense │   Loop    │ - No-Progress Hashing Stop  │
     └──────────────┬──────────────┘           └──────────────▲──────────────┘
                    │                                         │
                    ▼                                         │ (Repairable Output
     ┌─────────────────────────────┐                          │  Issue & Budget OK)
     │   Provider Adapter Port     │                          │
     │  - OpenAI Structured Format │                          │
     │  - Transient Retry Wrapper  │                          │
     └──────────────┬──────────────┘                          │
                    │ Normalized Output                       │
                    ▼                                         │
     ┌─────────────────────────────┐                          │
     │   Layer 1: Strict JSON Parse│ ── [Parse Error] ────────┤
     └──────────────┬──────────────┘                          │
                    │ JSON Object                             │
                    ▼                                         │
     ┌─────────────────────────────┐                          │
     │   Layer 2: Pydantic v2      │ ── [Schema Error] ───────┤
     │   Strict Type Validation    │                          │
     └──────────────┬──────────────┘                          │
                    │ Validated Model                         │
                    ▼                                         │
     ┌─────────────────────────────┐                          │
     │   Layer 3: Business Domain  │ ── [Business Rule Error] ┘
     │   Mechanical Invariant Rules│
     └──────────────┬──────────────┘
                    │ Trusted Domain Model
                    ▼
     ┌─────────────────────────────┐
     │  Canonical Serialization &  │
     │  Durable Success Audit      │
     └──────────────┬──────────────┘
                    │
                    ▼
       [ 200 OK: Trusted JSON Response ]
```

---

## ✨ Key Capabilities & Architectural Highlights

- **🔒 Zero-Trust Multi-Layer Validation Pipeline**:
  - **Layer 0 (Provider Constraint):** Native structured schema projection (`response_format={"type": "json_schema"}`).
  - **Layer 1 (Strict Parser):** Strict JSON parsing rejecting markdown wrappers, multiple objects, and loose syntax.
  - **Layer 2 (Pydantic v2 Validation):** Strict typing, bounds checking, string normalization, and `extra="forbid"`.
  - **Layer 3 (Mechanical Business Validation):** Deterministic cross-field validation (e.g. `Decimal` arithmetic for invoice totals with precision rounding, ticket priority classification rules).
- **🔁 Bounded, Reason-Aware Repair Engine**:
  - Distinguishes **Provider Resilience Retries** (network timeouts, 429 rate limits with jittered backoff) from **Validation Repair Retries** (malformed JSON, schema violation, math discrepancy).
  - Supplies precise, sanitized, content-free issue codes to the model for surgical self-correction.
  - **No-Progress Detection:** Cryptographic SHA-256 fingerprinting of `(canonical JSON + sorted issue codes)` immediately halts loops if the model repeats the same failure signature.
- **🛡️ Strict Privacy & Content-Free Audit Logging**:
  - Default audit records and logs store **metadata only** (latencies, token counts, attempt kinds, issue codes, input fingerprint hashes).
  - Raw prompts, responses, and customer PII are strictly barred from durable logs and OpenTelemetry traces.
- **⚡ Replay-Safe Idempotency**:
  - Client-scoped idempotency key support with AES-256-GCM encrypted cached responses and configurable TTL.
- **📦 Predefined, Versioned Schemas (V1)**:
  - `customer_profile:v1`: Customer identity extraction with RFC email syntax & age bounds.
  - `invoice_extraction:v1`: Multi-item financial extraction with rigorous `Decimal` cross-field math.
  - `support_ticket:v1`: Support triage categorization with automatic security escalation enforcement.

---

## 🚀 Quickstart

### 1. Prerequisites & Installation

Requires **Python 3.12+**. Using [`uv`](https://github.com/astral-sh/uv) is recommended for blazing-fast environment setup:

```bash
# Clone the repository
git clone https://github.com/pranjulya/validated-JSON-agent.git
cd validated-JSON-agent

# Set up virtual environment and install dependencies
uv venv .venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"

# Copy environment configuration
cp .env.example .env
```

### 2. Run the Interactive Demo

We provide an interactive, visual test script showcasing all capabilities (single-shot success, self-repair of hallucinated invoice totals, prompt injection defense, and schema discovery) without requiring a live OpenAI API key:

```bash
python demo.py
```

### 3. Start the Gateway Server

> **No API key needed to try it.** With `OPENAI_API_KEY` empty, the gateway uses a built-in
> offline `DemoProvider` (regex-based, **not an LLM**) so every endpoint and the whole
> validation/repair/audit pipeline work locally. Set `OPENAI_API_KEY` (or `PROVIDER_MODE=openai`)
> to call a real model. Audit metadata is stored in SQLite (`./gateway.db`) by default, or in
> PostgreSQL via `DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/db`.
> With `APP_ENV=production` the server refuses to start on the demo API keys / encryption key.

```bash
uvicorn structured_output_gateway.main:app --host 127.0.0.1 --port 8000 --reload
```

Check service health:
```bash
curl http://127.0.0.1:8000/health/live
# {"status":"alive","version":"1.0.0"}

curl http://127.0.0.1:8000/health/ready
# {"status":"ready","database":"connected","schemas_loaded":3}
```

---

## 📡 API Reference & Usage Examples

All `/v1/*` endpoints require the `Authorization: Bearer <API_KEY>` header.

### 1. Generate Trusted Structured Output

**Request (`POST /v1/generations`):**
```bash
curl -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer sk-gateway-demo-key-12345" \
  -H "Content-Type: application/json" \
  -d '{
    "schema_name": "invoice_extraction",
    "schema_version": "1",
    "input": "Invoice INV-9021 issued on 2026-08-20 in USD. Items: 3x Cloud Server at $40.00 each ($120.00), 1x Setup Fee at $50.00 ($50.00). Subtotal $170.00, Tax $17.00, Total $187.00."
  }'
```

**Response (`200 OK`):**
```json
{
  "request_id": "req_01J6ABCDEF123456",
  "schema_name": "invoice_extraction",
  "schema_version": "1",
  "status": "success",
  "data": {
    "invoice_number": "INV-9021",
    "invoice_date": "2026-08-20",
    "currency": "USD",
    "line_items": [
      {
        "description": "Cloud Server",
        "quantity": "3",
        "unit_price": "40.00",
        "line_total": "120.00"
      },
      {
        "description": "Setup Fee",
        "quantity": "1",
        "unit_price": "50.00",
        "line_total": "50.00"
      }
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

---

### 2. Discover Callable Schemas

**Request (`GET /v1/schemas`):**
```bash
curl http://127.0.0.1:8000/v1/schemas \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

**Response (`200 OK`):**
```json
{
  "schemas": [
    {
      "name": "customer_profile",
      "versions": ["1"],
      "latest_version": "1",
      "lifecycles": { "1": "active" }
    },
    {
      "name": "invoice_extraction",
      "versions": ["1"],
      "latest_version": "1",
      "lifecycles": { "1": "active" }
    },
    {
      "name": "support_ticket",
      "versions": ["1"],
      "latest_version": "1",
      "lifecycles": { "1": "active" }
    }
  ]
}
```

---

### 3. Predictable Error Envelope

When generation cannot produce a trusted result within configured cost & retry bounds, the gateway returns a deterministic error envelope without leaking internal stack traces or user PII:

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

---

## 📊 Failure Taxonomy & Resilience Strategy

The gateway categorizes all possible failure modes into a typed taxonomy:

| Failure Code | Layer | Disposition | HTTP Status | Public Behavior |
|---|---|---|:---:|---|
| `AUTHENTICATION_FAILED` | Edge | Stop | `401` | Unauthorized client key |
| `PAYLOAD_TOO_LARGE` | Edge | Stop | `413` | Exceeds 100 KiB payload limit |
| `SCHEMA_NOT_FOUND` | Registry | Stop | `404` | Requested schema key unknown |
| `SCHEMA_VERSION_DISABLED` | Registry | Stop | `409` | Schema version deprecated/disabled |
| `PROVIDER_RATE_LIMIT` | Provider | Provider Retry | `503` | Jittered exponential backoff |
| `PROVIDER_TIMEOUT` | Provider | Provider Retry | `504` | Retry within remaining deadline |
| `PROVIDER_REFUSAL` | Provider | Stop | `422` | Model safety refusal |
| `JSON_PARSE_ERROR` | Pipeline | Validation Repair | `422`* | Re-prompt with strict syntax requirements |
| `SCHEMA_VALIDATION_ERROR` | Pipeline | Validation Repair | `422`* | Re-prompt with exact field path & constraint |
| `BUSINESS_VALIDATION_ERROR` | Domain | Validation Repair | `422`* | Re-prompt with arithmetic or domain rule |
| `DEADLINE_EXCEEDED` | Orchestrator | Stop | `504` | Total 60s request budget elapsed |
| `PERSISTENCE_ERROR` | Audit | Bounded Retry / Fail Closed | `503` | Audit commit failure (fail-closed) |

*\* Returned after repair retries are exhausted.*

---

## 🧪 Testing & Quality Verification

The repository uses deterministic tests (about 85% line coverage) across unit, integration, fake-orchestration, and contract boundaries:

```bash
# Run all tests with coverage report
pytest --cov=structured_output_gateway tests/

# Run Ruff code style checks and formatting
ruff check src tests
ruff format --check src tests

# Run strict Mypy static type checking
mypy src tests
```

---

## 📂 Project Structure

```
├── Implementation.md               # Complete architecture & design specifications
├── README.md                       # Executive overview & technical documentation
├── pyproject.toml                  # Packaging & tooling configuration (Ruff, Mypy, Pytest)
├── Dockerfile                      # Production-hardened non-root multi-stage container
├── docker-compose.yml              # Local production simulation stack (Gateway + Postgres)
├── demo.py                         # Interactive CLI demonstration
│
├── src/structured_output_gateway/
│   ├── main.py                     # Application factory & FastAPI entrypoint
│   ├── config.py                   # Pydantic BaseSettings environment configuration
│   │
│   ├── domain/                     # Pure domain logic (Zero external framework dependencies)
│   │   ├── types.py                # Core domain value objects & type definitions
│   │   ├── failures.py             # Typed failure taxonomy & HTTP mappings
│   │   ├── policies.py             # Retry budgets, repair policies & progress hashing
│   │   ├── registry.py             # Versioned schema registry & latest_version resolution
│   │   ├── schema_projection.py    # Public JSON Schema & Provider-safe projector
│   │   ├── schemas/                # Authoritative Pydantic v2 schemas
│   │   │   ├── customer_profile_v1.py
│   │   │   ├── invoice_extraction_v1.py
│   │   │   └── support_ticket_v1.py
│   │   └── validators/             # Mechanical domain business validators
│   │       ├── customer_profile_v1.py
│   │       ├── invoice_extraction_v1.py
│   │       └── support_ticket_v1.py
│   │
│   ├── ports/                      # Dependency inversion interface ports
│   │   ├── provider.py             # LLM provider port
│   │   ├── repository.py           # Durable audit repository port
│   │   ├── clock.py                # Monotonic time & deadline port
│   │   └── telemetry.py            # Metrics & observability port
│   │
│   ├── application/                # Application orchestration
│   │   ├── parser.py               # Strict JSON parser
│   │   ├── prompt_builder.py       # Prompt builder with injection delimiters
│   │   └── orchestrator.py         # Structured generation lifecycle orchestrator
│   │
│   ├── infrastructure/             # Concrete adapters & external integrations
│   │   ├── providers/              # OpenAI & mock provider adapters
│   │   ├── persistence/            # In-memory & PostgreSQL audit repositories
│   │   └── observability/          # Prometheus metrics & structured JSON logger
│   │
│   └── api/                        # HTTP / Web layer (FastAPI)
│       ├── dependencies.py         # Auth & dependency injection
│       ├── errors.py               # Standardized error envelope handlers
│       └── routes/                 # Endpoint route controllers
│
├── tests/                          # Comprehensive deterministic test suites
│   ├── unit/                       # Unit tests for domain, schemas, validators
│   ├── integration/                # End-to-end orchestration & API route tests
│   └── fixtures/                   # Test fixtures & golden samples
│
└── docs/
    ├── architecture.md             # Detailed architectural deep-dive
    └── decisions/                  # Architecture Decision Records (ADRs 001-015)
```

---

## 🚢 Docker Deployment

Build and run using Docker Compose:

```bash
docker compose up --build -d
```

Verify the containerized deployment:
```bash
curl http://localhost:8000/health/ready
```

---

## 📜 License & Author

Created by **Pranjulya Bajpai**.  
Released under the **[MIT License](LICENSE)**.
