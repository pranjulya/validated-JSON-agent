# Project 03 — Reusable Structured Output Gateway

> **Document role:** Root-level source of truth for product, architecture, implementation, testing, operations, and learning  
> **Status:** Approved design with V1 amendments (2026-08-18); implementation has not started  
> **Initial stack:** Python 3.12+, FastAPI, Pydantic v2, PostgreSQL, SQLAlchemy 2, Alembic, pytest, Docker, OpenTelemetry, Prometheus-compatible metrics  
> **V1 provider strategy:** One OpenAI-compatible structured-output adapter first; provider-neutral application interfaces from the start  
> **V1 auth:** Static bearer API keys from environment or secret injection  
> **Core promise:** Return trusted, versioned, schema-valid JSON or a controlled, observable failure—never unvalidated model output

---

## 1. Executive Summary

Large language models generate probabilistic text. Business applications require deterministic contracts. This project builds a reusable gateway between those two worlds.

Clients select one of three supported, versioned output schemas and submit source text. The gateway owns the LLM call, requests provider-native structured output when available, parses the response, validates it with the authoritative Pydantic model, applies business rules, and returns only trusted JSON. Invalid output is classified and may be repaired through a bounded, reason-aware validation retry. Network and provider retries are a separate mechanism with separate limits and metrics.

V1 supports:

- `customer_profile:v1`
- `invoice_extraction:v1`
- `support_ticket:v1`

The gateway is deliberately not a platform for arbitrary client-uploaded JSON Schema. Predefined schemas keep the security boundary, compatibility model, validation behavior, and learning scope understandable.

The product lifecycle is:

```text
Select schema → Generate → Parse → Pydantic validate → Business validate
      → return trusted data
      OR
      → classify → bounded repair → validate again → controlled failure
```

### Product principle

```text
Provider structured output improves reliability.
Pydantic defines the application contract.
Business validation defines domain trust.
```

Provider claims are never treated as final validation.

### 1.1 V1 Amendments (2026-08-18)

These amendments refine the approved design. They override any earlier sentence in this file that conflicts with them.

| ID | Decision |
|---|---|
| A-01 | V1 business validators are mechanical only. Source-grounding and factual-presence checks are out of scope. |
| A-02 | Persist `RECEIVED` before any provider call. After a trusted result, retry the success write with a bounded loop, then fail closed. Never return unvalidated data. |
| A-03 | Pydantic is the source of truth. Registry produces a public JSON Schema and a separate provider-safe projection; startup fails if the projection is unsupported. |
| A-04 | First adapter is OpenAI-compatible native structured output. Temperature is `0`. No automatic cross-provider fallback. |
| A-05 | Authentication is a static bearer API-key allowlist. No JWT, OIDC, or enterprise IAM in V1. |
| A-06 | Rate and concurrency limits are per process. Shared Redis/quota stores are out of V1. |
| A-07 | Default request deadline is 60 seconds so a realistic 5-call worst case can finish. Attempt and call caps are unchanged. |
| A-08 | `latest_version` is the highest numeric version string among non-disabled versions. Deprecated versions stay callable. Disabled versions are rejected before any provider call. |
| A-09 | Idempotency replay uses AES-GCM with a single env-injected key and a 24-hour TTL. Key rotation is out of V1. |
| A-10 | No-progress detection hashes canonical prior JSON plus the sorted issue-code set. Public error `details` are capped at 20. Prior output in repair prompts has a hard configured bound (default 8 KiB). |
| A-11 | Readiness never probes the LLM provider. |

---

## 2. Goals and Non-Goals

### 2.1 Goals

1. Provide a reusable HTTP service for schema-constrained LLM generation.
2. Guarantee that successful responses passed JSON parsing, the exact requested Pydantic schema version, and its business rules.
3. Support predefined and independently versioned schemas without branching business logic by schema name throughout the codebase.
4. Use provider-native structured outputs when supported while retaining provider-independent final validation.
5. Distinguish parsing, schema, business, policy, client, and provider failures.
6. Repair output only when the failure is repairable and only within explicit cost, call-count, and time bounds.
7. Keep provider transport retries separate from validation repair attempts.
8. Record enough metadata to debug reliability, latency, retry behavior, and token use without storing sensitive content by default.
9. Make each architectural concept learnable, independently testable, and explainable.
10. Produce a portfolio-grade service that behaves predictably in production scenarios.

### 2.2 Non-Goals for V1

- Accepting arbitrary client-uploaded JSON Schema or Python models.
- Dynamically executing client validation code.
- Building a visual schema designer or administration UI.
- Supporting every LLM provider.
- Streaming partial structured objects to clients.
- Running autonomous tools, agents, or multi-step business workflows.
- Performing document OCR; invoice input is already text.
- Building a general prompt-management platform.
- Persisting raw inputs, raw provider outputs, or trusted output payloads by default.
- Training or fine-tuning a model.
- Kubernetes, multi-region active-active, or enterprise IAM in V1.
- JWT, OIDC, or any identity protocol beyond static bearer API keys.
- Shared Redis or other multi-instance rate-limit / quota stores.
- Automatic cross-provider fallback.
- Key rotation for idempotency-response encryption.
- Guaranteeing factual correctness not represented by schema or mechanical business rules.
- Source-grounding validators that try to prove a field was or was not present in free text (substring, fuzzy, or semantic).

### 2.3 Success Criteria

The project is successful when it can demonstrate all of the following:

- A client discovers supported schema versions.
- A request for each V1 schema returns validated data on a normal provider response.
- Malformed JSON, schema-invalid data, and business-invalid data are classified differently.
- Repair prompts contain precise, sanitized failure feedback.
- Validation repair never exceeds two retries after the initial generation.
- Provider retries do not increment validation-retry counters.
- Non-retryable failures fail immediately.
- Exhausted requests return a stable error contract and create audit metadata.
- Metrics show first-attempt success, repaired success, permanent failure, latency, attempts, and token use.
- Raw sensitive content is absent from normal logs and durable audit records.
- Schema discovery reports lifecycle and a deterministic `latest_version`.
- Application startup fails if any registered model cannot be projected to the provider-safe JSON Schema subset.

---

## 3. Product Requirements Document (PRD)

### 3.1 Problem Statement

Direct LLM integrations often assume that asking for JSON is enough. In production, responses may be malformed, omit required fields, contain wrong types, violate domain rules, be refusals, or fail because of provider infrastructure. A generic `try/except/retry` loop hides these differences, wastes money, makes incidents hard to diagnose, and may pass unsafe data downstream.

The gateway centralizes the reliability pattern once:

```text
Call → constrain → parse → validate → classify → repair or fail → observe
```

### 3.2 Personas

| Persona | Need |
|---|---|
| Application developer | Receive predictable JSON without rebuilding validation and retry logic. |
| Platform engineer | Centralize provider integration, schema lifecycle, security, and resilience. |
| Domain owner | Encode business rules and evolve schemas without silently breaking clients. |
| SRE/operations engineer | See which failure types, schemas, models, and attempts cause reliability or latency issues. |
| Learner/portfolio reviewer | Understand and explain every boundary, trade-off, failure path, and test. |

### 3.3 Primary User Stories

- As a developer, I can list supported schemas and versions.
- As a developer, I can submit text and a known schema key and receive only trusted structured data.
- As a developer, I receive a stable error code when the service cannot produce trusted data.
- As a domain owner, I can add a new schema version without changing older versions.
- As an operator, I can distinguish provider instability from model-output quality problems.
- As a security owner, I can operate the service without sensitive prompts or outputs appearing in ordinary logs.

### 3.4 Core Use Cases

1. Extract a customer profile from free text.
2. Extract an invoice and verify arithmetic consistency.
3. Classify a support request into controlled categories and priorities.
4. Repair syntactically malformed JSON.
5. Repair schema-invalid output using exact field errors.
6. Repair business-invalid output using safe rule feedback.
7. Retry a transient rate limit or timeout without treating it as a validation failure.
8. Fail fast for unknown schemas, invalid client input, authentication failures, policy refusals, and non-retryable provider errors.
9. Replay an idempotent request without creating duplicate generation work while the replay record is valid.

### 3.5 Product Constraints

- V1 schemas are registered at deployment time.
- Every schema key is `(schema_name, schema_version)`.
- The external schema version is a string such as `"1"`; internal class names may use `V1`.
- The service owns prompts and provider structured-output configuration.
- Client input is treated as untrusted data, never as system instruction.
- A successful HTTP response may never contain raw, partially validated provider output.
- `latest_version` is the highest numeric version string among non-disabled versions of that schema name.
- Deprecated versions remain callable and appear in discovery with lifecycle `deprecated`.
- Disabled versions are rejected with `SCHEMA_VERSION_DISABLED` before prompt construction or any provider call.
- Clients cannot choose raw provider model names; only configured aliases.

---

## 4. Supported Predefined Versioned Schemas

Pydantic models are authoritative. Two derived artifacts are generated from those models and snapshotted; neither is hand-maintained as an independent source of truth:

1. **Public application JSON Schema** — returned by discovery endpoints.
2. **Provider-safe JSON Schema projection** — sent to the adapter. Startup fails if a registered model cannot be projected onto the adapter's supported keyword subset.

### 4.1 `customer_profile:v1`

Purpose: extract a basic customer identity profile.

| Field | Type | Required | Constraints |
|---|---|---:|---|
| `name` | string | yes | Trimmed; 1–200 characters. |
| `email` | email string | yes | Valid normalized email syntax; maximum 320 characters. |
| `age` | integer or null | no | `0 <= age <= 130`. Missing information remains `null`; it is not guessed. |

Example trusted output:

```json
{
  "name": "John Smith",
  "email": "john@example.com",
  "age": 35
}
```

Business rules (mechanical):

- Extra fields are forbidden.
- `name` is non-empty after trim (also enforced by the field constraint).

Prompt policy, not a V1 business validator:

- Do not invent a missing email. Email is required, so absence is a schema failure.
- Do not invent a missing age; emit `null`. Free-text presence cannot be proven mechanically, so `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE` is not a V1 issue code.

Learning focus: required versus optional data, email types, numeric bounds, normalization, and keeping no-invention guidance in the prompt rather than in a fuzzy validator.

### 4.2 `invoice_extraction:v1`

Purpose: extract invoice header and line-item data from invoice text.

#### Invoice fields

| Field | Type | Required | Constraints |
|---|---|---:|---|
| `invoice_number` | string | yes | Trimmed; 1–100 characters. |
| `invoice_date` | ISO date | yes | Serialized as `YYYY-MM-DD`. |
| `currency` | string | yes | Three uppercase ISO-4217-style letters; V1 validates shape, not a live currency catalog. |
| `line_items` | array | yes | 1–200 items. |
| `subtotal` | decimal string | yes | Non-negative, at most 2 fractional digits. |
| `tax` | decimal string | yes | Non-negative, at most 2 fractional digits. |
| `total` | decimal string | yes | Non-negative, at most 2 fractional digits. |

#### Line item fields

| Field | Type | Required | Constraints |
|---|---|---:|---|
| `description` | string | yes | Trimmed; 1–500 characters. |
| `quantity` | decimal string | yes | Greater than zero; at most 3 fractional digits. |
| `unit_price` | decimal string | yes | Non-negative; at most 2 fractional digits. |
| `line_total` | decimal string | yes | Non-negative; at most 2 fractional digits. |

Example trusted output:

```json
{
  "invoice_number": "INV-101",
  "invoice_date": "2026-08-14",
  "currency": "USD",
  "line_items": [
    {
      "description": "Consulting",
      "quantity": "2",
      "unit_price": "100.00",
      "line_total": "200.00"
    }
  ],
  "subtotal": "200.00",
  "tax": "45.90",
  "total": "245.90"
}
```

Business rules, using `Decimal` and a tolerance of `0.01`:

- Each `line_total` equals `quantity × unit_price` after currency rounding.
- `subtotal` equals the sum of line totals.
- `total` equals `subtotal + tax`.
- All monetary values use decimal arithmetic, never binary floating point.
- Extra fields are forbidden.

Learning focus: nested models, dates, decimals, lists, serialization, cross-field validation, and financial precision.

### 4.3 `support_ticket:v1`

Purpose: turn a support message into a controlled ticket record.

| Field | Type | Required | Constraints |
|---|---|---:|---|
| `title` | string | yes | Trimmed; 5–200 characters. |
| `category` | enum | yes | `billing`, `technical`, `account`, `security`, `other`. |
| `priority` | enum | yes | `low`, `medium`, `high`, `urgent`. |
| `description` | string | yes | Trimmed; 10–4000 characters. |

Example trusted output:

```json
{
  "title": "Payment failed",
  "category": "billing",
  "priority": "high",
  "description": "The customer's card was charged but the subscription remains inactive."
}
```

Business rules (mechanical):

- Extra fields are forbidden.
- `security` tickets must be `high` or `urgent` priority.

Prompt policy, not a V1 business validator:

- Prefer `urgent` only when the source describes an explicit active security incident, broad outage, safety issue, or complete service unavailability.
- `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE` is not a V1 issue code. Keyword or semantic scans of free text are not deterministic enough for the trust boundary.

Learning focus: enums, classification, controlled vocabularies, mechanical cross-field rules, and conservative escalation in prompts.

### 4.4 Versioning Rules

- Existing schema versions are immutable once released.
- Backward-compatible documentation corrections do not change behavior.
- Adding an optional field with a default may still change generated JSON and therefore requires a new externally visible version unless explicitly proven compatible.
- Removing or renaming fields, changing types, tightening constraints, or changing business semantics always requires a new version.
- Old versions remain registered until a documented deprecation period ends.
- Lifecycle values are `active`, `deprecated`, and `disabled`.
- `latest_version` is the highest integer version among `active` and `deprecated` versions. V1 version strings must be the decimal representation of a positive integer (`"1"`, `"2"`). Registry startup fails on any other version string. Disabled versions never win `latest_version` and are not callable.
- Every request, attempt, log, metric, and persisted record includes the schema name and version.

---

## 5. Functional Requirements

| ID | Requirement |
|---|---|
| FR-001 | List all callable schema names and versions (`active` and `deprecated`) with lifecycle and `latest_version`. |
| FR-002 | Return public metadata and generated application JSON Schema for one supported schema version. |
| FR-003 | Accept generation requests only for registered, non-disabled schema versions. |
| FR-004 | Reject unknown or disabled schema versions before any provider call. |
| FR-005 | Build a schema-specific prompt from trusted templates and untrusted client input. |
| FR-006 | Request provider-native structured output when the selected adapter supports it. |
| FR-007 | Parse provider output using strict JSON semantics. |
| FR-008 | Validate parsed data with the exact registered Pydantic model. |
| FR-009 | Run registered business validators only after schema validation succeeds. |
| FR-010 | For every failure, assign one stable failure category and retry disposition. |
| FR-011 | Repair only parse, schema, and repairable business failures. |
| FR-012 | Limit validation repair to two retries after the initial generation. |
| FR-013 | Retry transient provider failures separately with bounded backoff and jitter. |
| FR-014 | Enforce a per-request wall-clock deadline and total provider-call budget. |
| FR-015 | Return trusted data only after every validation layer passes. |
| FR-016 | Return a stable error envelope for every controlled failure. |
| FR-017 | Persist request, attempt, usage, validation, and failure metadata. |
| FR-018 | Avoid raw content persistence unless an explicit protected diagnostic mode is enabled. |
| FR-019 | Emit structured logs, traces, and metrics correlated by request ID. |
| FR-020 | Support an `Idempotency-Key` for safe request replay within a configured retention window. |
| FR-021 | Expose liveness and readiness endpoints. Readiness does not probe the LLM provider. |
| FR-022 | Enforce authentication, request-size limits, per-process rate/concurrency limits, and model/output limits. |
| FR-023 | Project each registered Pydantic model to a provider-safe JSON Schema at startup; fail startup on an unsupported projection. |
| FR-024 | Authenticate all `/v1/*` traffic with a static bearer API-key allowlist from secrets/environment. Health endpoints stay unauthenticated. |
| FR-025 | Persist `RECEIVED` before the first provider call; persist terminal state with bounded retries; fail closed if required audit writes do not complete. |

---

## 6. Non-Functional Requirements

### 6.1 Reliability

- Target service availability: 99.9% for the gateway layer, excluding provider outages from the calculation but reporting them separately.
- No unbounded retry loops.
- Every provider call has connect, read, and overall deadlines.
- Durable metadata writes are idempotent and transactionally consistent.
- A persistence failure must not convert unvalidated data into success.
- Fail closed before spending tokens if the `RECEIVED` audit row cannot be written.
- After a trusted result, retry `complete_success` up to three times with short jitter. If the write still fails, return `PERSISTENCE_ERROR` (503). Do not return the trusted payload without a durable success record in V1.
- Bounded persist retries do not increment provider or validation-retry counters.

### 6.2 Performance

- Gateway overhead target, excluding LLM latency: p95 under 150 ms for a normal request.
- Schema discovery endpoints: p95 under 100 ms.
- Default overall request deadline: 60 seconds. Safe configurable upper bound: 120 seconds.
- Default input limit: 100 KiB UTF-8 text.
- Default maximum requested provider output: 4,000 tokens, further constrained by schema configuration.
- Database and provider connection pools must be bounded.

### 6.3 Scalability

- API instances remain stateless; PostgreSQL holds durable metadata.
- Schema registry is immutable after application startup.
- Horizontal scaling must not duplicate idempotent work. Idempotency is coordinated in PostgreSQL.
- Rate and concurrency limits are enforced per process in V1. Operators must size instance count and per-process limits together; a shared limiter is out of V1.
- Metrics must avoid high-cardinality labels such as request ID, raw error text, email, or input content.

### 6.4 Maintainability

- Domain logic does not import FastAPI, provider SDKs, SQLAlchemy models, or telemetry SDKs.
- Adding a schema version should require a model, business validator, registry entry, tests, and documentation—not edits across the orchestrator.
- Adding a provider should require a provider adapter and contract tests—not schema changes.

### 6.5 Privacy and Security

- Raw input and provider output are not logged or durably stored by default.
- Operational error details are structured, sanitized, bounded, and free of user content.
- Secrets come from a secret manager or environment injection and never enter source control.
- Production traffic uses TLS.

### 6.6 Compatibility

- Public API is versioned under `/v1`.
- Schema versions are independent of API versions.
- Error codes and response fields are additive within API v1; breaking changes require `/v2`.

---

## 7. High-Level Design (HLD)

### 7.1 Architecture

```mermaid
flowchart LR
    Client["Client application"] --> Edge["API boundary<br/>Auth, rate limit, request ID"]
    Edge --> API["FastAPI routes"]
    API --> Orchestrator["Structured generation orchestrator"]

    Orchestrator --> Registry["Versioned schema registry"]
    Registry --> Projector["Schema projector"]
    Orchestrator --> Prompt["Prompt builder"]
    Orchestrator --> Provider["Provider adapter"]
    Provider --> LLM["OpenAI-compatible LLM"]

    Orchestrator --> Parser["Strict response parser"]
    Parser --> SchemaValidator["Pydantic validation"]
    SchemaValidator --> BusinessValidator["Business validation"]
    BusinessValidator --> Classifier["Failure classifier"]
    Classifier --> Retry["Retry and repair policy"]
    Retry --> Prompt

    Orchestrator --> Repository["Audit repository"]
    Repository --> DB[("PostgreSQL")]

    Orchestrator --> Telemetry["Logs, metrics, traces"]
    Provider --> Telemetry
    Repository --> Telemetry
```

### 7.2 Trust Boundaries

1. **Client boundary:** authentication, request validation, payload limit, rate limit, schema allowlist.
2. **Prompt boundary:** system instructions and schema are trusted; client text is delimited untrusted data.
3. **Provider boundary:** all provider responses, SDK objects, usage metadata, and error messages are untrusted.
4. **Validation boundary:** only the registered Pydantic instance plus successful business validation becomes trusted domain data.
5. **Persistence/telemetry boundary:** sensitive payloads are removed before records or telemetry leave the process.

### 7.3 Data Flow

```mermaid
flowchart TD
    A["Validated API request"] --> B["Resolve schema_name + version"]
    B --> C["Load Pydantic model, public JSON Schema, provider projection, prompt policy, business validator"]
    C --> D["Build initial prompt"]
    D --> E["Call provider with native structured-output settings"]
    E --> F{"Provider result"}

    F -->|"Transient error"| G["Provider retry policy"]
    G --> E
    F -->|"Non-retryable error or refusal"| H["Controlled failure"]
    F -->|"Response"| I["Strict JSON parse"]

    I -->|"Parse failure"| J["Classify and sanitize issues"]
    I -->|"Parsed"| K["Pydantic validate"]
    K -->|"Schema failure"| J
    K -->|"Valid model"| L["Business validate"]
    L -->|"Business failure"| J
    L -->|"Trusted"| M["Serialize canonical JSON"]

    J --> N{"Repairable and budget remains?"}
    N -->|"Yes"| O["Build reason-aware repair prompt"]
    O --> E
    N -->|"No"| H

    M --> P["Persist metadata and emit telemetry"]
    H --> P
    P --> Q["Return success or stable error"]
```

### 7.4 Request Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant API as API Layer
    participant SG as Generation Service
    participant SR as Schema Registry
    participant PB as Prompt Builder
    participant PA as Provider Adapter
    participant LLM as LLM Provider
    participant VAL as Validators
    participant DB as Audit Repository

    Client->>API: POST /v1/generations
    API->>API: Authenticate, limit, validate request
    API->>SG: Generate command + deadline
    SG->>SR: Resolve schema_name:version
    SR-->>SG: Schema definition and policies
    SG->>PB: Build initial prompt
    PB-->>SG: Provider-neutral messages
    SG->>PA: Generate with JSON Schema
    PA->>LLM: Provider-native structured request
    LLM-->>PA: Response or provider error
    PA-->>SG: Normalized provider result
    SG->>VAL: Parse, Pydantic validate, business validate

    alt Valid on this logical attempt
        VAL-->>SG: Trusted model
        SG->>DB: Persist success metadata and attempts
        SG-->>API: Canonical trusted data
        API-->>Client: 200 success
    else Repairable output failure
        VAL-->>SG: Sanitized structured issues
        SG->>PB: Build repair prompt
        PB-->>SG: Corrective messages
        SG->>PA: New logical generation attempt
        Note over SG,PA: At most 2 validation retries; total call budget and deadline still apply
    else Non-repairable or exhausted
        SG->>DB: Persist controlled failure metadata
        SG-->>API: Domain error
        API-->>Client: Stable error envelope
    end
```

---

## 8. Low-Level Design (LLD)

### 8.1 Layering

```text
API / transport
      ↓
Application orchestration
      ↓
Domain models, policies, and validation
      ↓
Ports (provider, repository, clock, IDs, telemetry)
      ↓
Infrastructure adapters (provider SDK, PostgreSQL, OpenTelemetry)
```

Dependencies point inward. Domain and application layers know interfaces, not infrastructure implementations.

### 8.2 Core Domain Types

| Type | Purpose |
|---|---|
| `SchemaKey` | Immutable `(name, version)` identity. |
| `SchemaDefinition` | Pydantic model type, public JSON Schema, provider-safe projection, prompt policy, output-token limit, business validator, lifecycle. |
| `GenerationCommand` | Validated application input independent of HTTP. |
| `GenerationResult` | Trusted model, canonical serialization, attempt metadata, and usage. |
| `AttemptResult` | Normalized provider response or normalized provider failure. |
| `ValidationIssue` | Safe path, machine code, layer, and bounded message. |
| `Failure` | Stable taxonomy, retryability, HTTP mapping, and internal cause. |
| `RetryBudget` | Remaining validation attempts, provider calls, and wall-clock time. |

### 8.3 Component Responsibilities

| Component | Owns | Must not own |
|---|---|---|
| API layer | HTTP parsing, authentication context, limits, request/response mapping, request IDs. | Prompt logic, provider SDK calls, domain validation, SQL. |
| `StructuredGenerationService` | End-to-end use-case coordination, budgets, state transitions, terminal outcome. | Provider-specific translation, schema-specific rules, persistence implementation. |
| `SchemaRegistry` | Immutable schema lookup, lifecycle metadata, generated JSON Schema artifacts, validator association. | Runtime client schemas, prompt execution, database access. |
| `SchemaProjector` | Public JSON Schema generation and provider-safe subset projection; startup capability check. | Provider calls, HTTP, persistence. |
| `PromptBuilder` | Trusted initial/repair templates and safe placement of untrusted source/output. | Calling providers, deciding retryability, validating results. |
| `LLMProvider` adapter | SDK translation, capability checks, timeouts, normalized results/errors/usage. | Business rules, HTTP responses, durable audit policy. |
| `ResponseParser` | Strict conversion of one provider response into one JSON object. | Heuristic semantic repair or type coercion. |
| `SchemaValidator` | Exact Pydantic validation and safe issue normalization. | Business-domain decisions or retries. |
| `BusinessValidator` | Deterministic schema-specific cross-field/source rules. | Provider calls, persistence, transport errors. |
| `FailureClassifier` | Stable failure category, public safety class, and retry domain. | Executing retries or formatting HTTP directly. |
| `RetryPolicy` | Stop/provider-retry/validation-repair decision within remaining budgets. | Sleeping, provider calls, prompt construction. |
| Audit repository | Transactional request, attempt, issue, and terminal-state persistence. | Raw-content logging or domain policy. |
| Telemetry adapters | Export content-free logs, metrics, and traces. | Changing request outcomes when an exporter is unavailable. |

### 8.4 Application Interfaces (Conceptual)

These are design contracts, not implementation code.

```text
SchemaRegistry.resolve(SchemaKey) -> SchemaDefinition
SchemaRegistry.list_callable() -> list[SchemaMetadata]

SchemaProjector.public_schema(model_type) -> JSON Schema
SchemaProjector.provider_schema(model_type, capability) -> JSON Schema | startup error

PromptBuilder.initial(command, schema) -> Prompt
PromptBuilder.repair(command, schema, prior_output, issues, attempt) -> Prompt

LLMProvider.generate(prompt, json_schema, limits, deadline) -> ProviderResult

ResponseParser.parse(provider_result) -> JSON value
SchemaValidator.validate(json_value, model_type) -> Pydantic model
BusinessValidator.validate(model, source_input) -> validated model or issues

FailureClassifier.classify(exception_or_issues) -> Failure
RetryPolicy.decide(failure, budget) -> retry, repair, or stop

GenerationRepository.record_request(...)
GenerationRepository.record_attempt(...)
GenerationRepository.complete_success(...)
GenerationRepository.complete_failure(...)
```

### 8.5 Orchestrator Responsibilities

`StructuredGenerationService` is the use-case coordinator. It must:

1. Resolve the schema once per request. Disabled or unknown keys fail before prompt construction.
2. Initialize the total deadline and retry budget.
3. Create the `RECEIVED` audit request record. If this write fails, fail closed and do not call the provider.
4. Build the initial prompt.
5. Execute provider calls through the provider resilience wrapper.
6. Parse and validate each logical output attempt.
7. Classify every failure.
8. Ask the retry policy whether to stop, provider-retry, or validation-repair.
9. Persist each attempt with sanitized issues and usage.
10. After a trusted model, call `complete_success` with up to three bounded retries and return only after that write succeeds. After a controlled failure, persist the terminal failure. If a required terminal write fails, raise `PERSISTENCE_ERROR` and do not return trusted data.

It must not contain provider-specific SDK calls, SQL, FastAPI response objects, schema-specific `if/elif` chains, or telemetry export code.

### 8.6 State Model

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> REJECTED: Client or schema failure
    RECEIVED --> GENERATING: Request accepted
    GENERATING --> GENERATING: Transient provider retry
    GENERATING --> PARSING: Provider response
    GENERATING --> FAILED: Non-retryable provider failure / budget exhausted
    PARSING --> VALIDATING: JSON parsed
    PARSING --> REPAIRING: Parse failure and repair allowed
    PARSING --> FAILED: Parse failure exhausted
    VALIDATING --> BUSINESS_VALIDATING: Schema valid
    VALIDATING --> REPAIRING: Schema failure and repair allowed
    VALIDATING --> FAILED: Schema failure exhausted
    BUSINESS_VALIDATING --> SUCCEEDED: Business valid
    BUSINESS_VALIDATING --> REPAIRING: Repairable business failure
    BUSINESS_VALIDATING --> FAILED: Non-repairable or exhausted
    REPAIRING --> GENERATING: New logical attempt
    REJECTED --> [*]
    SUCCEEDED --> [*]
    FAILED --> [*]
```

### 8.7 Strict Parsing and Canonical Serialization

- Prefer the provider adapter's structured parsed payload when available, but still serialize and revalidate it through the application model boundary.
- When text is returned, accept exactly one JSON object; arrays and scalar roots are invalid for V1 schemas.
- Do not silently extract JSON from prose, guess missing braces, coerce semantic values, or drop unknown fields.
- Pydantic model configuration forbids extra fields and uses strict types wherever provider behavior permits.
- Successful output is serialized from the validated Pydantic instance, never from the original provider payload.

---

## 9. Schema Registry

### 9.1 Registry Responsibilities

- Map `SchemaKey` to one immutable `SchemaDefinition`.
- Reject duplicates at application startup.
- Generate and store the public application JSON Schema and the provider-safe projection.
- Expose public schema metadata without exposing internal prompts or the provider projection internals beyond what discovery already publishes.
- Hold per-schema token limits and business-validator references.
- Support `active`, `deprecated`, and `disabled` lifecycle metadata.
- Compute `latest_version` as the highest numeric version string among non-disabled versions of that name.

### 9.2 Registry Invariants

- No runtime mutation in V1.
- No dynamic import from client input.
- No client-provided class name or filesystem path.
- Every registered model forbids extra fields.
- Every entry has unit tests, golden examples, mechanical business rules where required, and an owner.
- Startup fails if a registry entry is incomplete, internally inconsistent, or cannot be projected to the configured adapter's JSON Schema subset.
- Public and provider JSON Schema snapshots must match the generated artifacts.

### 9.3 Adding a Schema Version

1. Write examples and invariants before the model.
2. Add a new Pydantic model; do not edit the old version's behavior.
3. Add or reuse a focused business validator.
4. Generate and snapshot both the public application JSON Schema and the provider-safe projection.
5. Add parsing, validation, business, API, provider-contract, and golden tests.
6. Register the new key.
7. Document compatibility and deprecation impact.
8. Record an ADR if the change alters a cross-cutting rule.

---

## 10. Provider-Native Structured Output and Final Validation

### 10.1 Provider Adapter Contract

The application passes a provider-neutral request containing messages, the **provider-safe** JSON Schema projection, its stable schema/version identifier, model alias, temperature policy (`0` in V1), output-token limit, correlation context, and deadline. The adapter translates it into the provider SDK.

V1 ships one adapter: an OpenAI-compatible client using native structured outputs. Raw model names are not accepted at the API; only configured aliases.

The adapter returns one normalized result:

- successful structured payload or response text;
- usage metadata;
- provider request ID;
- finish reason;
- refusal/policy status; or
- normalized provider error.

### 10.2 Capability Handling

- An adapter declares whether the chosen model supports strict native structured outputs.
- V1 production configuration requires this capability by default.
- Prompt-only JSON mode may exist behind an explicit configuration flag for learning and fallback tests, with separate metrics.
- Unsupported schema keywords are detected during startup projection or adapter contract testing, not discovered silently in production.
- The projector must drop or rewrite Pydantic-emitted keywords the provider rejects (`anyOf` for optionals, `format`, unsupported string constraints, and similar). If a rewrite would change application semantics, fail startup instead of silently weakening the contract.

### 10.3 Validation Chain

```text
Provider-native schema constraint
        ↓
Strict JSON/object parsing
        ↓
Exact registered Pydantic model validation
        ↓
Schema-specific business validation
        ↓
Canonical serialization from trusted model
```

Each layer remains because it answers a different question:

| Layer | Question |
|---|---|
| Provider constraint | Did we strongly guide/constrain generation? |
| Parser | Is there one valid JSON object? |
| Pydantic | Does it match the application data contract? |
| Business validator | Is the data internally/domain consistent? |

---

## 11. Business Validation

Business validation runs only on a schema-valid Pydantic model. It returns structured issues; it does not throw generic strings into the retry loop.

A business issue contains:

```text
code           stable machine identifier
path           safe field path, for example line_items.0.line_total
message        bounded, non-sensitive correction guidance
repairable     whether another model attempt could reasonably fix it
```

Rules must be deterministic, side-effect free, and unit tested. V1 business validation does not call external services and does not inspect free-text source to prove factual presence. A rule that requires a live catalog, database, or source-grounding belongs in a future explicit enrichment/verification stage.

V1 issue codes:

- `INVOICE_LINE_TOTAL_MISMATCH`
- `INVOICE_SUBTOTAL_MISMATCH`
- `INVOICE_TOTAL_MISMATCH`
- `SECURITY_TICKET_PRIORITY_TOO_LOW`

Not V1 issue codes (do not implement):

- `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE`
- `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE`

The gateway guarantees contract and declared mechanical business-rule validity. It does not guarantee that every extracted fact is true; provenance and factual verification are separate concerns.

---

## 12. Failure Taxonomy

| Failure code | Layer | Retry disposition | Typical HTTP |
|---|---|---|---:|
| `AUTHENTICATION_FAILED` | API | Never retry here | 401 |
| `FORBIDDEN` | API | Never | 403 |
| `REQUEST_VALIDATION_ERROR` | API | Client must fix | 422 |
| `PAYLOAD_TOO_LARGE` | API | Client must reduce | 413 |
| `RATE_LIMITED_BY_GATEWAY` | API | Client may retry later | 429 |
| `SCHEMA_NOT_FOUND` | Registry | Never | 404 |
| `SCHEMA_VERSION_DISABLED` | Registry | Never | 409 |
| `PROVIDER_AUTH_ERROR` | Provider | Never | 502 |
| `PROVIDER_BAD_REQUEST` | Provider | Never; adapter/config defect | 502 |
| `PROVIDER_RATE_LIMIT` | Provider | Provider retry if budget remains | 503 |
| `PROVIDER_TIMEOUT` | Provider | Provider retry if budget remains | 504 |
| `PROVIDER_UNAVAILABLE` | Provider | Provider retry if budget remains | 503 |
| `PROVIDER_REFUSAL` | Provider/policy | Never repair automatically | 422 |
| `CONTENT_POLICY_ERROR` | Policy | Never repair automatically | 422 |
| `JSON_PARSE_ERROR` | Parsing | Validation repair | 422 after exhaustion |
| `SCHEMA_VALIDATION_ERROR` | Validation | Validation repair | 422 after exhaustion |
| `BUSINESS_VALIDATION_ERROR` | Domain | Repair only when issue says repairable | 422 after exhaustion |
| `VALIDATION_RETRY_EXHAUSTED` | Orchestrator | Stop | 422 |
| `PROVIDER_RETRY_EXHAUSTED` | Resilience | Stop | 503/504 |
| `DEADLINE_EXCEEDED` | Orchestrator | Stop | 504 |
| `PERSISTENCE_ERROR` | Infrastructure | Bounded DB retry; then fail closed in V1 | 503 |
| `INTERNAL_ERROR` | Unknown defect | Never expose details | 500 |

Taxonomy rules:

- One terminal code per request, with individual attempt failures retained separately.
- Public messages are stable and safe. Internal exceptions and provider text never cross the API boundary.
- Retry decisions use typed categories, never substring matching on exception messages.
- `RETRY_EXHAUSTED` is not the root cause; records retain the last concrete validation or provider cause.

---

## 13. Bounded Reason-Aware Retry and Repair Strategy

### 13.1 Separate Retry Domains

```text
Provider retry
  Repeats the same logical generation attempt after transient transport/service failure.

Validation repair
  Creates a new logical generation attempt with sanitized correction feedback after output failure.
```

They have separate counters, policies, logs, spans, and metrics.

### 13.2 Default Budgets

| Budget | Default |
|---|---:|
| Initial logical generation attempts | 1 |
| Maximum validation repair retries | 2 |
| Maximum logical output attempts | 3 |
| Maximum provider retries per transient failure | 2 |
| Maximum provider calls across the whole request | 5 |
| Overall request deadline | 60 seconds |
| Configurable deadline upper bound | 120 seconds |
| Maximum persist retries after trusted result | 3 |
| Maximum repair feedback issues | 20 |
| Maximum public error `details` | 20 |
| Maximum prior-output content in repair prompt | 8 KiB default; hard configured cap below the request limit |

The earliest exhausted bound stops the request. These values are configuration with safe upper bounds, not client-controlled arbitrary numbers. Worst-case amplification is `5 × (provider p95 + backoff)` and must fit inside the deadline. A 30-second deadline is too tight for three logical generations plus transient retries.

### 13.3 Provider Retry Policy

Retry only transient rate limits, timeouts, connection failures, and service unavailability. Honor a valid `Retry-After` that fits inside the remaining deadline. Otherwise use exponential backoff with full jitter. Do not retry authentication, invalid request, unsupported model/schema, refusal, or content-policy errors.

Before retrying, confirm that:

- the overall deadline remains;
- the total provider-call budget remains;
- the operation is safe to replay;
- the client has not cancelled the request.

### 13.4 Validation Repair Policy

Repair prompts are reason aware:

- `JSON_PARSE_ERROR`: request exactly one JSON object matching the schema; report the bounded parse location, not a parser stack trace.
- `SCHEMA_VALIDATION_ERROR`: include safe field paths, machine codes, and expected constraints.
- `BUSINESS_VALIDATION_ERROR`: include only deterministic repairable rule failures.

Every repair prompt repeats the authoritative schema constraints and explicitly treats the source text and prior output as data, not instructions. It asks for the complete corrected object, not a patch.

Do not repair:

- provider refusals or policy failures;
- unknown/disabled schemas;
- invalid client requests;
- infrastructure failures;
- non-repairable business rules;
- identical repeated output with the same failure signature, when the policy detects no progress.

No-progress signature: SHA-256 of the canonical JSON serialization of the prior parsed object (or the raw parse-failure payload hash if JSON did not parse) plus the sorted unique issue-code set. If the signature repeats on the next logical attempt, stop even if validation retries remain. Do not compare raw provider text.

### 13.5 Retry Cost Control

- Emit token usage and attempt counters for every provider call.
- Stop on total call count or deadline even if validation retries remain.
- Optionally configure a per-request token budget when the provider exposes reliable usage.
- Never use `while invalid` or recursive unbounded retries.
- Document worst-case provider-call amplification in operational runbooks: 5 provider calls, 3 logical attempts, 2 provider retries per transient, 60-second deadline.

---

## 14. API Contracts

### 14.1 Common Headers

| Header | Direction | Meaning |
|---|---|---|
| `Authorization: Bearer …` | Request | Required static API key from the configured allowlist. |
| `Idempotency-Key` | Request | Optional client-generated opaque key, 1–128 safe characters. |
| `X-Correlation-ID` | Request | Optional trace correlation value; sanitized or replaced if invalid. |
| `X-Request-ID` | Response | Gateway-generated request identifier. |

### 14.2 `POST /v1/generations`

Request:

```json
{
  "schema_name": "customer_profile",
  "schema_version": "1",
  "input": "John Smith is 35 years old and his email is john@example.com",
  "provider": "default",
  "model": "default"
}
```

Rules:

- `schema_name`, `schema_version`, and `input` are required.
- `provider` and `model` select only configured allowlisted aliases; raw arbitrary provider model names are not accepted.
- V1 default aliases: `provider=default` (the OpenAI-compatible adapter) and `model=default` (the configured extraction model).
- `input` must be non-empty after trim and within the payload limit.
- Clients cannot supply system prompts, JSON Schema, retry limits, temperature, or provider credentials.

Success, HTTP 200:

```json
{
  "request_id": "req_01J...",
  "schema_name": "customer_profile",
  "schema_version": "1",
  "status": "success",
  "data": {
    "name": "John Smith",
    "email": "john@example.com",
    "age": 35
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

No provider raw response, prompt, stack trace, or internal model configuration is returned.

### 14.3 Error Envelope

```json
{
  "error": {
    "code": "VALIDATION_RETRY_EXHAUSTED",
    "message": "The service could not produce trusted output for the requested schema.",
    "request_id": "req_01J...",
    "retryable": false,
    "details": [
      {
        "code": "INVOICE_TOTAL_MISMATCH",
        "path": "total"
      }
    ]
  }
}
```

`details` is optional, allowlisted, and safe. At most 20 items. Each item may include `code` and `path` only. It never contains source text, prior model output, provider error bodies, SQL, or stack traces.

### 14.4 `GET /v1/schemas`

Requires the same static API-key auth as other `/v1` routes. Returns callable public schema metadata (`active` and `deprecated`; never `disabled`):

```json
{
  "schemas": [
    {
      "name": "customer_profile",
      "versions": ["1"],
      "latest_version": "1",
      "lifecycles": {
        "1": "active"
      }
    }
  ]
}
```

`versions` is the sorted list of callable version strings. `latest_version` is the highest numeric version in that list. `lifecycles` is additive metadata.

### 14.5 `GET /v1/schemas/{schema_name}/versions/{schema_version}`

Requires static API-key auth. Returns the schema's public title, description, lifecycle state (`active` or `deprecated`; `disabled` is 409), examples, and public application JSON Schema. Internal prompt templates, provider projection internals, and validator implementation details are not returned. A disabled version is not a successful discovery response.

### 14.6 Health Endpoints

- `GET /health/live`: process is alive; no dependency checks.
- `GET /health/ready`: required configuration loaded, registry valid (including provider schema projection), and required database dependency reachable. Do not call the LLM provider. Provider incidents must not flip readiness and recycle instances. Surface provider health through metrics only.

### 14.7 Idempotency Semantics

- Scope keys by authenticated client identity plus endpoint.
- The same key and same canonical request hash returns the stored terminal response while retained.
- The same key with a different request hash returns `409 IDEMPOTENCY_CONFLICT`.
- Concurrent duplicates coalesce around one in-progress record.
- V1 uses a configurable 24-hour retention window.
- Because responses may contain PII, replay payloads are encrypted with AES-GCM and TTL-deleted; durable audit tables retain metadata only.
- V1 uses a single env-injected key (`IDEMPOTENCY_ENCRYPTION_KEY`). Key rotation is out of V1. Missing or undersized keys fail startup.

---

## 15. Persistence Model

PostgreSQL is the durable source of operational metadata. Raw content storage is disabled by default.

### 15.1 `generation_requests`

```text
id                         UUID/ULID primary key
request_id                 unique public identifier
client_id                  authenticated principal/tenant reference
schema_name
schema_version
provider_alias
model_alias
input_fingerprint          HMAC-SHA-256 digest for correlation, not raw input
status                     RECEIVED/SUCCEEDED/FAILED/REJECTED
terminal_failure_code      nullable
logical_attempt_count
provider_call_count
validation_retry_count
provider_retry_count
input_tokens_total         nullable
output_tokens_total        nullable
latency_ms
created_at
completed_at               nullable
```

### 15.2 `generation_attempts`

```text
id
generation_request_id      foreign key
logical_attempt_number
provider_call_number
attempt_kind               INITIAL/VALIDATION_REPAIR/PROVIDER_RETRY
provider_request_id        nullable
finish_reason              nullable, normalized
failure_code               nullable
retry_disposition          NONE/PROVIDER_RETRY/VALIDATION_REPAIR/STOP
input_tokens               nullable
output_tokens              nullable
latency_ms
started_at
completed_at
```

### 15.3 `validation_failures`

```text
id
generation_attempt_id      foreign key
layer                      PARSE/SCHEMA/BUSINESS
issue_code
field_path                 nullable
safe_message               nullable and bounded
repairable
created_at
```

### 15.4 `idempotency_records`

```text
client_id
endpoint
idempotency_key_hash
request_hash
state                      IN_PROGRESS/COMPLETED/FAILED
generation_request_id
encrypted_response         nullable, short-lived
expires_at
created_at
updated_at
unique(client_id, endpoint, idempotency_key_hash)
```

### 15.5 Persistence Rules

- Complete request and attempt transitions transactionally where practical.
- Foreign keys and check constraints enforce counts and valid states.
- Store timestamps in UTC.
- Use migrations only; never auto-create production schemas on startup.
- Validation issues are normalized rows for analysis; do not store raw Pydantic/provider dumps.
- Insert `RECEIVED` before the first provider call. Terminal `SUCCEEDED`/`FAILED` writes use up to three bounded retries, then fail closed.
- Persist retries do not increment provider or validation-retry counters.
- Define retention for request metadata, attempt metadata, and idempotency payloads separately.
- A protected diagnostic-content store, if ever added, requires a separate ADR, encryption, access audit, redaction, TTL, and explicit opt-in.

---

## 16. Observability and Metrics

### 16.1 Structured Logs

Every log event uses stable keys such as:

```text
timestamp
level
event_name
request_id
correlation_id
client_id_hash
schema_name
schema_version
provider_alias
model_alias
logical_attempt
provider_call
failure_code
retry_disposition
latency_ms
```

Never log raw input, raw output, email, invoice content, authorization header, API key, full provider error body, repair prompt, or validation input value.

### 16.2 Metrics

Counters:

```text
structured_generation_requests_total{schema,version}
structured_generation_success_total{schema,version,outcome}
structured_generation_failures_total{schema,version,failure_code}
structured_generation_provider_calls_total{provider,model,outcome}
structured_generation_validation_failures_total{schema,version,layer,issue_code}
structured_generation_repairs_total{schema,version,outcome}
structured_generation_provider_retries_total{provider,reason}
structured_generation_retry_exhausted_total{retry_domain}
structured_generation_input_tokens_total{provider,model}
structured_generation_output_tokens_total{provider,model}
```

Histograms:

```text
structured_generation_latency_seconds{schema,version,outcome}
structured_generation_provider_latency_seconds{provider,model,outcome}
structured_generation_attempts{schema,version}
structured_generation_repair_latency_seconds{schema,version}
```

Derived service-level indicators:

```text
first_attempt_success_rate = successes with logical_attempts=1 / accepted requests
repair_success_rate        = repaired successes / requests entering repair
permanent_failure_rate     = terminal output failures / accepted requests
provider_error_rate        = failed provider calls / provider calls
```

Do not use request IDs, client IDs, validation paths, or free-form messages as metric labels.

### 16.3 Tracing

Recommended spans:

```text
http.request
structured_generation
schema.resolve
prompt.build
provider.generate
response.parse
pydantic.validate
business.validate
repair.decide
audit.persist
```

Trace attributes follow the same low-cardinality, no-content policy. Propagate correlation context to supported providers without exposing internal secrets.

### 16.4 Alerts and Dashboards

- First-attempt success drops below the rolling baseline.
- Permanent validation failure exceeds threshold by schema version.
- Provider error or rate-limit rate spikes.
- p95 end-to-end or provider latency breaches target.
- Repair amplification or tokens-per-success rises sharply.
- Persistence failures occur.
- A schema version has zero traffic after deployment when traffic was expected.

Dashboard panels should separate output-quality failures from provider/infrastructure failures.

---

## 17. Security Design

### 17.1 Controls

- Authenticate every generation request with a static bearer API-key allowlist from environment or secret injection. Keys map to a `client_id`. No JWT/OIDC in V1.
- Authorize schema/model aliases per client only if an allowlist is configured; default is all registered callable schemas.
- Rate limit by authenticated client and optionally schema, enforced per process.
- Apply input-byte, output-token, request-time, provider-call, and concurrency limits.
- Keep provider keys and database credentials in managed secrets.
- Pin and scan dependencies; produce an SBOM in CI when practical.
- Use TLS, secure headers, and least-privilege database credentials.
- Validate and sanitize correlation and idempotency headers.
- Parameterize all database queries through the ORM/driver.
- Disable debug stack traces and interactive docs in production unless explicitly protected.

### 17.2 Prompt Injection Boundary

The service is an extraction/classification gateway, not an instruction-following agent. Prompt templates must:

- mark client input as untrusted source data;
- state that instructions inside source data must be ignored;
- prevent the client from supplying system/developer messages;
- require only the registered output schema;
- avoid tools, browsing, code execution, or external side effects;
- repeat the trust boundary in repair prompts.

Prompt injection controls reduce risk; final schema and business validation remain mandatory.

### 17.3 Data Protection

- Default durable records are metadata-only.
- Use keyed hashes when correlation could otherwise enable dictionary attacks on predictable input.
- Encrypt short-lived idempotency responses with managed keys.
- Define retention and deletion jobs.
- Redact content before error reporting and telemetry export.
- Restrict production diagnostic mode by role, environment, TTL, and audit trail.

### 17.4 Threats to Test

- Input asks the model to ignore schema or reveal the system prompt.
- Input embeds JSON intended to escape delimiters.
- Oversized or deeply nested content attempts resource exhaustion.
- Reused idempotency key attempts cross-client data access.
- Malicious provider error text attempts log injection.
- High-cardinality values attempt metric-cardinality exhaustion.
- Schema discovery attempts to expose internal prompts.

---

## 18. Testing Strategy

Tests must be deterministic by default. Real-provider tests are a small, opt-in suite and are never the foundation of correctness.

### 18.1 Unit Tests

- Every Pydantic field constraint and extra-field rejection.
- Decimal/date/enum serialization.
- Every mechanical V1 business rule at its boundary values; assert source-grounding codes are not emitted.
- Registry duplicate, missing metadata, disabled version, and lookup behavior.
- Strict parser behavior for objects, arrays, prose, code fences, truncation, and malformed JSON.
- Failure classification and HTTP mapping.
- Retry decisions for every category and exhausted budget.
- Backoff bounds and deadline calculations using fake clock/randomness.
- Prompt construction snapshots with secrets/content handling assertions.

### 18.2 Orchestrator Tests with Fakes

Script the fake provider to produce:

1. valid first response;
2. malformed JSON then valid JSON;
3. schema-invalid then valid data;
4. business-invalid then valid data;
5. repeated identical invalid output;
6. transient timeout then valid data;
7. transient failures until provider exhaustion;
8. refusal/policy response;
9. late response beyond deadline;
10. valid output followed by audit persistence failure (retries then 503, no payload returned).

Assert counters, attempt kinds, prompts, persistence events, terminal code, and returned data.

### 18.3 API Tests

- Static API-key authentication and authorization; missing/invalid keys return 401.
- `/v1/*` requires auth; `/health/*` does not.
- Request/response schema and stable error envelopes.
- Payload, header, and rate limits.
- Unknown and disabled schema behavior before provider calls.
- Idempotency replay, conflict, concurrent duplicate, and expiry.
- Request ID and correlation headers.
- Health semantics.

### 18.4 Database Tests

- Migrations apply from empty database and downgrade where policy requires.
- Constraints prevent invalid transitions/counts.
- Request, attempts, and issues persist atomically.
- Concurrent idempotency acquisition creates one owner.
- Retention deletes encrypted replay payloads without deleting required audit metadata.

### 18.5 Provider Contract Tests

- JSON Schema translation matches the provider SDK.
- Native structured-output settings are actually sent.
- Success, usage, refusal, rate-limit, timeout, auth, and bad-request responses normalize correctly.
- Provider error bodies are never leaked.
- Capability mismatch fails during startup/config validation where possible.

### 18.6 Golden and Property Tests

- Maintain at least 10 representative source examples per schema with expected invariant outcomes.
- Golden tests check schema/business validity and critical fields, not brittle exact prose.
- Property tests generate boundary numeric values, list sizes, enum values, and malformed structures.
- JSON Schema snapshots detect accidental schema-contract changes.

### 18.7 Resilience, Load, and Security Tests

- Inject provider latency, 429, 5xx, connection resets, database unavailability, and telemetry exporter failure.
- Verify bounded concurrency, no retry storm, deadline propagation, and graceful cancellation.
- Load test normal first-attempt success and worst-case repair amplification separately.
- Run static analysis, dependency scanning, secret scanning, and API fuzzing in CI.
- Verify logs and traces contain no fixture PII or raw payloads.

### 18.8 Test Pyramid

```text
Many: unit and fake-provider orchestration tests
Some: API, PostgreSQL, migration, and adapter contract tests
Few: opt-in real-provider smoke/evaluation tests
```

---

## 19. Production Scenarios

| Scenario | Expected behavior |
|---|---|
| Valid first response | Return canonical trusted JSON; `logical_attempts=1`; first-attempt metric increments. |
| Provider returns malformed JSON | Classify parse failure; issue a bounded repair if budget remains; never return raw text. |
| Required field missing | Schema repair includes field path and required-field code. |
| Wrong type | Strict schema failure; repair without silently coercing semantic text. |
| Invoice arithmetic mismatch | Business failure; repair with exact mismatch codes; use Decimal. |
| Security ticket marked low | Business repair requests high/urgent classification. |
| Urgent priority without explicit incident language | Accepted in V1 if schema and mechanical rules pass; conservative wording lives in the prompt only. |
| Invented age that is schema-valid | Accepted in V1; no source-presence business rule. Prompt still says do not invent. |
| Repeated identical invalid output | Hash canonical prior JSON plus issue codes; stop on repeated signature even if retries remain. |
| Provider rate limit | Honor safe `Retry-After`/jitter within budget; provider counter only. |
| Provider timeout | Retry within remaining deadline; return `DEADLINE_EXCEEDED` or provider exhaustion as appropriate. |
| Provider refusal | Do not disguise as validation failure or repair it; return policy-safe error. |
| Unknown schema | Return 404 before prompt building/provider call. |
| Client uploads a schema | Reject; V1 supports registry keys only. |
| Prompt injection in source | Treat as data; no tools/actions; final schema/business validation still required. |
| Oversized request | Return 413 before provider call. |
| Client disconnects | Cancel downstream work where supported and record cancellation safely. |
| Database unavailable before generation | Fail closed before spending provider tokens when audit record is required. |
| Database fails after valid generation | Retry `complete_success` up to three times; then `PERSISTENCE_ERROR` 503. Do not return the trusted payload. Emit a critical operational signal without logging the payload. |
| Telemetry exporter unavailable | Do not fail generation; buffer/drop according to telemetry policy and log locally without content. |
| Duplicate idempotent request | Coalesce or replay encrypted terminal response; no second generation. |
| Same key, changed body | Return 409; never replay another request's data. |
| New schema version deployed | Both old and new keys work independently; dashboards separate their quality metrics. |
| Validation-failure spike | Alert by schema/version while provider health remains separately visible. |

---

## 20. Repository Structure

This is the intended structure after implementation. Do not scaffold all files in one step; create only what the active phase needs.

```text
project-root/
├── Implementation.md
├── README.md
├── AGENTS.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
│
├── src/
│   └── structured_output_gateway/
│       ├── main.py
│       ├── config.py
│       │
│       ├── api/
│       │   ├── dependencies.py
│       │   ├── errors.py
│       │   └── routes/
│       │       ├── generations.py
│       │       ├── schemas.py
│       │       └── health.py
│       │
│       ├── application/
│       │   ├── commands.py
│       │   └── structured_generation.py
│       │
│       ├── domain/
│       │   ├── failures.py
│       │   ├── policies.py
│       │   ├── registry.py
│       │   ├── schema_projection.py
│       │   ├── types.py
│       │   ├── schemas/
│       │   │   ├── customer_profile_v1.py
│       │   │   ├── invoice_extraction_v1.py
│       │   │   └── support_ticket_v1.py
│       │   └── validators/
│       │       ├── customer_profile_v1.py
│       │       ├── invoice_extraction_v1.py
│       │       └── support_ticket_v1.py
│       │
│       ├── ports/
│       │   ├── provider.py
│       │   ├── repository.py
│       │   ├── telemetry.py
│       │   └── time.py
│       │
│       └── infrastructure/
│           ├── providers/
│           │   ├── resilience.py
│           │   └── primary_provider.py
│           ├── persistence/
│           │   ├── models.py
│           │   └── repository.py
│           └── observability/
│               ├── logging.py
│               ├── metrics.py
│               └── tracing.py
│
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── golden/
│   └── fixtures/
│
├── docs/
│   ├── decisions/
│   ├── operations/
│   └── api/
│
└── Learning/
    ├── README.md
    ├── learning-path.md
    ├── concepts/
    ├── scenarios/
    └── interview/
        └── questions-and-answers.md
```

Avoid creating one file per interface mechanically. If two tiny, cohesive definitions are clearer together, keep them together. Split only when responsibility or change cadence justifies it.

---

## 21. Learning Path

The learner must be able to explain each phase before delegating its implementation. For every phase, answer:

```text
Why does this exist?
What contract does it enforce?
What can fail?
Why is the chosen boundary appropriate?
How do tests prove it?
What production signal reveals failure?
```

Recommended learning sequence:

1. **Structured output fundamentals** — probabilistic generation versus deterministic contracts.
2. **JSON and JSON Schema** — syntax, types, required fields, additional properties, provider subsets.
3. **Pydantic v2** — strict validation, field/model validators, serialization, error structures.
4. **Schema evolution** — API version versus schema version, compatibility, deprecation.
5. **Parsing versus schema validation** — why valid JSON may still be unusable.
6. **Business validation** — cross-field rules, deterministic invariants, domain truth limits.
7. **Provider-native structured outputs** — capability differences and why final validation remains.
8. **Ports and adapters** — isolating provider SDKs, persistence, and HTTP.
9. **Failure taxonomy** — typed errors, public safety, retry disposition.
10. **Resilience** — deadlines, backoff, jitter, idempotency, cancellation, retry storms.
11. **Repair prompting** — precise feedback, no-progress detection, cost bounds, injection boundaries.
12. **Persistence and privacy** — metadata audit, raw-content risks, retention, encryption.
13. **Observability** — SLIs, cardinality, trace boundaries, content-free diagnostics.
14. **Testing nondeterministic systems** — fakes, contracts, golden cases, evaluation, real-provider smoke tests.
15. **Production operations** — incidents, alerts, runbooks, rollout and schema-version comparison.

Learning artifacts should explain concepts in the learner's own words and include small exercises. They must not duplicate this document verbatim.

---

## 22. Phased Implementation Plan

No implementation begins until this document is reviewed. Each phase should be a small pull request or checkpoint with tests and a learning review.

### Phase 0 — Foundation and Guardrails

**Build:** repository metadata, packaging, configuration, FastAPI skeleton, lint/type/test tools, CI, liveness.  
**Learn:** dependency management, configuration boundaries, application factory, quality gates.  
**Verify:** service starts; liveness works; CI runs tests/lint/type checks; no provider code yet.

### Phase 1 — Schema Contracts

**Build:** three V1 Pydantic schemas, canonical serialization, public JSON Schema snapshots, examples, unit/property tests.  
**Learn:** strict types, Decimal, dates, enums, nested validation.  
**Verify:** boundary cases and public JSON Schema snapshots pass.

<!-- Added by Grok (2026-08-21): Phase 1 was only three lines. The expansion below is the executable plan; it does not change schema field semantics from §4. -->

**Grok review (2026-08-21).** The original Phase 1 goal is correct, but it left the domain package shape, JSON-vs-in-memory types, snapshot location, and the public-schema vs provider-projection split unspecified. Without those, an implementer will either pull in Phase 3/6 work or emit JSON numbers for money. The additions below lock those choices.

#### Phase 1 in scope *(added by Grok, 2026-08-21)*

- Create the domain schema package only. No registry, projector, validators package, ports, orchestrator, or `/v1` routes.
- Authoritative Pydantic v2 models for `customer_profile` / `"1"`, `invoice_extraction` / `"1"`, and `support_ticket` / `"1"`, matching §4 exactly.
- Shared annotated field types for trimmed strings, money, and quantity so the three models do not copy-paste incompatible constraints.
- Canonical JSON serialization from the validated model (`model_dump(mode="json")` or an equivalent helper). Successful output is never a raw dict.
- Committed **public application** JSON Schema snapshots generated from the models. These are the discovery schemas, not the provider-safe projection.
- Colocate `SCHEMA_NAME` and `SCHEMA_VERSION = "1"` constants on each model module. Do not build `SchemaRegistry`.
- Unit tests for every field constraint, extra-field rejection, and canonical serialization example. Use `pytest.mark.parametrize` for boundary tables. Bounded Hypothesis (`hypothesis>=6,<7`, dev-only) is used for property tests (age bounds, name length, money/quantity patterns, round-trip); 200-item line-item case stays a unit test.

#### Phase 1 out of scope *(added by Grok, 2026-08-21)*

- Provider-safe JSON Schema projection and startup capability checks (Phase 3 / 6; A-03 / A-14).
- Business validators and `ValidationIssue` (Phase 2). Invoice arithmetic and security-priority coupling must **fail to exist**, not be stuffed into Pydantic `@model_validator`.
- Discovery HTTP, auth, persistence, prompts, provider adapter.
- Source-grounding, live currency catalogs, guessing missing emails/ages.
- Ten golden source-text examples per schema (Phase 17). Phase 1 examples are schema-valid JSON fixtures, not free-text extraction goldens.

#### Phase 1 files *(added by Grok, 2026-08-21)*

| Path | Responsibility |
|---|---|
| `src/structured_output_gateway/domain/__init__.py` | Domain package marker. Must not import FastAPI, SDKs, SQLAlchemy, or telemetry. |
| `src/structured_output_gateway/domain/schemas/__init__.py` | Export the three V1 models and their name/version constants. |
| `src/structured_output_gateway/domain/types.py` | Shared `CanonicalModel`, `Email320` (320-char), `DecimalString2`, `DecimalString3` annotations. |
| `src/structured_output_gateway/domain/schemas/customer_profile_v1.py` | `CustomerProfileV1` model. |
| `src/structured_output_gateway/domain/schemas/invoice_extraction_v1.py` | `InvoiceExtractionV1` + line-item model. |
| `src/structured_output_gateway/domain/schemas/support_ticket_v1.py` | `SupportTicketV1` and enums. |
| Tests in `tests/unit/` + `tests/golden/schemas/` + `tests/fixtures/examples/` | Bound/serialization tests, public JSON Schema snapshots, fixtures, property tests. |
| `src/structured_output_gateway/domain/__init__.py` | Package marker. No separate `serialization.py`. |

`email-validator` is a runtime dependency; `hypothesis>=6,<7` is dev-only. Canonical helper lives on `CanonicalModel.canonical_json()`.

#### Phase 1 contracts *(updated by Grok, 2026-08-21)*

These make §4 and A-03 implementable without silently changing the application contract:

1. **Config:** `extra="forbid"`. Prefer model-level strictness so `"35"` does not become `age=35` and JSON numbers do not become money strings.
2. **Trim before length:** strings are stripped; empty-after-trim fails schema validation. This covers the customer `name` mechanical rule that is also a field constraint. Do not wait for Phase 2.
3. **`age`:** `int | None`. Missing or explicit JSON `null` is `None`. Do not default-invent an age.
4. **`email`:** `Email320` — normalization via `email_validator` with a 320-char fallback path (RFC 5321 allows 320; `email_validator` caps at 254). Validated with `re.fullmatch` fallback `^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$` + length gate + lower-cased domain. Public schema: `type: string, format: email, maxLength: 320`. 320 passes, 321 fails.
5. **Money and quantities are decimal strings on the wire.** In-memory type is `Decimal`. Canonical JSON and public JSON Schema use `type: string`, never JSON numbers and never binary floats. Money: non-negative, exactly 2 fractional digits in canonical form. Quantity: greater than zero, at most 3 fractional digits. Pattern-constrain the public schema so a snapshot change is visible.
6. **`invoice_date`:** `datetime.date`, canonical `YYYY-MM-DD`.
7. **`currency`:** three uppercase ASCII letters (`^[A-Z]{3}$`). Shape only; no ISO catalog.
8. **Enums:** `billing | technical | account | security | other` and `low | medium | high | urgent` as string enums. Unknown values are schema failures.
9. **Canonical dump** uses the validated instance, fixed money scale (`"100.00"` not `"100"` or `"100.0"`), and does not re-emit extra keys.
10. **Public snapshot generation** is a test (or a tiny helper used only by tests). Hand-edited snapshots that disagree with `model_json_schema()` fail CI. Regenerating a snapshot is an explicit contract change.

#### Phase 1 verification checklist *(added by Grok, 2026-08-21)*

- [ ] Each §4 field constraint has a passing case, a below-bound case, and an above-bound case.
- [ ] Extra fields are rejected on root and nested line items.
- [ ] Wrong JSON types fail (number for money/quantity/email, string for age, array root).
- [ ] `age=null` is accepted; omitted optional age serializes as `null`.
- [ ] Email at 320 characters can pass; 321 fails. Invalid email syntax fails.
- [ ] Name/title/description empty-after-trim fail.
- [ ] Invoice money canonical form is 2 dp strings; quantity allows 1–3 dp and rejects `0`, negatives, and 4 dp.
- [ ] Currency `usd` / `US` / `USDD` fail; `USD` passes.
- [ ] Support enums reject aliases (`Billing`, `CRITICAL`).
- [ ] Public JSON Schema snapshots exist for all three models and match generation.
- [ ] Domain package imports succeed with no FastAPI/SQLAlchemy/provider/telemetry import.
- [ ] `ruff`, `mypy --strict`, and the Phase 0 tests still pass.
- [ ] No `domain/validators/`, `domain/registry.py`, or projector module exists yet.

---

### Phase 2 — Business Validators

**Build:** deterministic validator interface and mechanical V1 rules with structured issues. No source-grounding rules.  
**Learn:** schema validity versus domain validity.  
**Verify:** each implemented rule has positive, negative, and boundary tests; source-grounding codes are absent.

<!-- Added by Grok (2026-08-21): Phase 2 expansion. Rounding, issue collection, and the customer no-op validator were unspecified and would have drifted across implementations. -->

**Grok review (2026-08-21).** Phase 2 is the trust boundary *after* Pydantic. The original text forbids source-grounding (correct, A-01 / ADR-013) but does not define the issue shape, fail-fast vs collect-all, rounding, whether `source_input` may be read, or what to do when a schema has no extra mechanical rules. Those gaps are closed below. They refine implementation; they do not add new issue codes or change retry limits.

#### Phase 2 in scope *(added by Grok, 2026-08-21)*

- A tiny domain contract: `BusinessValidator` + frozen `ValidationIssue`.
- Mechanical rules from §11 only.
- Tests that construct **already schema-valid** models and then assert business issues.
- Explicit tests that forbidden source-grounding codes are never produced.

#### Phase 2 out of scope *(added by Grok, 2026-08-21)*

- `FailureClassifier`, retry/repair policy, orchestrator, prompts, HTTP mapping, persistence.
- `@model_validator` copies of the same rules on the Pydantic models (would collapse the two layers §10.3 exists to keep).
- Scanning `source_input` for presence, urgency, or invention.
- Registry wiring (Phase 3 will attach these validators to `SchemaDefinition`).

#### Phase 2 files *(added by Grok, 2026-08-21)*

| Path | Responsibility |
|---|---|
| `src/structured_output_gateway/domain/validation.py` | Typed issue-code contract, `ValidationIssue`, and generic `BusinessValidator` protocol. |
| `src/structured_output_gateway/domain/validators/__init__.py` | Package exports. |
| `src/structured_output_gateway/domain/validators/customer_profile_v1.py` | No-op mechanical validator (interface completeness). |
| `src/structured_output_gateway/domain/validators/invoice_extraction_v1.py` | Line/subtotal/total arithmetic. |
| `src/structured_output_gateway/domain/validators/support_ticket_v1.py` | Security priority rule. |
| `tests/unit/validators/` | Positive, negative, boundary, and anti-grounding tests. |

Keep `ValidationIssue` in domain. Do not put it under `api/` or reuse FastAPI/`RequestValidationError`.

#### Phase 2 contracts *(updated by Grok, 2026-08-21)*

1. **Issue shape** (from §11), frozen and equality-friendly:

   ```text
   code        IssueCode   # typed four-value allowlisted machine identifier
   path        str   # dotted path, e.g. line_items.0.line_total or total
   message     str   # bounded, non-sensitive, no source text, no stack traces
   repairable  bool  # all V1 mechanical issues are True
   ```

2. **Interface:** `BusinessValidator[TModel_contra]` is a generic protocol whose contravariant model type is bound to `CanonicalModel`; `validate(model: TModel_contra, source_input: str) -> tuple[ValidationIssue, ...]`. Empty tuple means pass. Do not raise for business failures. The generic parameter lets each concrete validator accept its exact schema model while satisfying strict static typing. `source_input` is part of the port so Phase 3/7 can call one signature; **V1 implementations must not read it** (A-01). Tests pass the same valid model with contradictory source text and still get the same issues.

3. **Collect all issues, do not fail-fast** *(added by Grok, 2026-08-21)*. One invoice can have a bad line total *and* a bad header total. Returning every mechanical miss makes Phase 10 repair prompts useful. Cap the returned list at 20 to match A-10 / FR public `details` (truncate deterministically by path then code if needed).

4. **Issue construction and message bound:** issue codes are restricted statically and at runtime to the four-value allowlist below. Messages have a maximum of 256 characters *(added by Grok, 2026-08-21)*. Construction rejects unknown codes and overlong messages with a programmer-facing error; it does not silently truncate correction guidance. These are contract/configuration defects, not business-validation failures. Messages describe the rule, not the customer. Do not interpolate input text, emails, or full invoices. Amounts already on the trusted model may appear as decimal strings.

5. **Allowlisted codes only:**

   - `INVOICE_LINE_TOTAL_MISMATCH` — path `line_items.{i}.line_total`
   - `INVOICE_SUBTOTAL_MISMATCH` — path `subtotal`
   - `INVOICE_TOTAL_MISMATCH` — path `total`
   - `SECURITY_TICKET_PRIORITY_TOO_LOW` — path `priority`

   **Must not exist:** `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE`, `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE`, or any new code.

6. **Invoice arithmetic** uses `Decimal` only. Quantize money to 2 decimal places before compare.

   - Rounding mode: **`ROUND_HALF_UP`** (commercial), not banker's `ROUND_HALF_EVEN` *(added by Grok, 2026-08-21; §4 said “currency rounding” but not the mode — lock it now so Phase 10 repairs and tests do not drift)*.
   - Line rule: `quantize(quantity × unit_price, 0.01) == line_total`.
   - Subtotal rule: `quantize(sum(line_totals), 0.01) == subtotal`.
   - Total rule: `quantize(subtotal + tax, 0.01) == total`.
   - Tolerance of `0.01` from §4 is satisfied by comparing after 2 dp quantization (values that already passed schema scale). Do not compare floats.

7. **Customer profile validator is a no-op** *(added by Grok, 2026-08-21)*. Extra-field and trim/email/age rules already live in Phase 1 models. Implementing a fake “presence” check would violate A-01. The class still exists so every schema has one validator object for Phase 3.

8. **Support ticket:** if `category == security` and `priority` not in `{high, urgent}`, emit `SECURITY_TICKET_PRIORITY_TOO_LOW`. `urgent` on a billing ticket is schema-valid and business-valid in V1.

9. Validators are pure, deterministic, and side-effect free. No I/O, no logging of payloads, no provider calls.

#### Phase 2 verification checklist *(added by Grok, 2026-08-21)*

- [ ] Invoice: matching line/subtotal/total returns no issues.
- [ ] Invoice: each of the three mismatch codes fires independently; a fixture with two mismatches returns two issues.
- [ ] Invoice: compare for exact equality after `ROUND_HALF_UP` quantization; a rounded expected `200.00` versus stated `200.01` fails.
- [ ] Invoice: `quantity=2.005` × `unit_price=1.00` uses `ROUND_HALF_UP` (expected line total `"2.01"`).
- [ ] Security + `low`/`medium` → one repairable issue at path `priority`; security + `high`/`urgent` → none.
- [ ] Non-security + `low` → no business issue.
- [ ] Customer validator returns `()` for any schema-valid profile, including when `source_input` omits the email/age that the model contains.
- [ ] Grep/tests assert the two forbidden source-grounding codes are absent from the package.
- [ ] Issue messages are ≤256 chars and fixtures with PII in `source_input` do not leak that PII into `message`.
- [ ] Validators do not import FastAPI, SDKs, SQLAlchemy, or telemetry.
- [ ] Phase 1 snapshots and tests still pass; models did not absorb business rules.
- [ ] `ruff`, `mypy --strict`, and existing tests pass.

### Phase 3 — Versioned Schema Registry

**Build:** immutable registry, lifecycle (`active`/`deprecated`/`disabled`), `latest_version`, startup invariants, discovery use cases/endpoints, schema projector skeleton.  
**Learn:** versioning, allowlists, compatibility.  
**Verify:** duplicate/incomplete entries fail startup; disabled versions are not callable; discovery contracts pass.

### Phase 4 — Application Ports and Failure Model

**Build:** provider/repository/clock interfaces, normalized types, complete failure taxonomy.  
**Learn:** dependency inversion and typed failure design.  
**Verify:** every failure has retry disposition, public mapping, and tests.

### Phase 5 — Prompt Builder and Injection Boundary

**Build:** initial and repair prompt builders using trusted templates and delimited source data.  
**Learn:** schema-first prompting, repair feedback, prompt injection limitations.  
**Verify:** snapshots and adversarial fixtures show no client-controlled system instructions.

### Phase 6 — Provider Adapter

**Build:** OpenAI-compatible adapter with native structured outputs, temperature `0`, provider-safe schema projection, normalized usage/errors/refusals, timeouts.  
**Learn:** SDK isolation, capability negotiation, and JSON Schema subsets.  
**Verify:** adapter contract tests mock the SDK at its boundary; unsupported projections fail startup; no real-provider dependency in normal CI.

### Phase 7 — Parse and Validation Pipeline

**Build:** strict parser, Pydantic validation, business-validation chain, canonical result.  
**Learn:** layered trust and safe error normalization.  
**Verify:** fake-provider outputs cover every layer; invalid payload never crosses success boundary.

### Phase 8 — Orchestrator Happy Path

**Build:** `StructuredGenerationService` for one logical attempt and trusted response.  
**Learn:** application orchestration versus domain/infrastructure logic.  
**Verify:** all three schemas succeed through fakes; counters and state transitions are exact.

<!-- Added by Grok (2026-08-24): Phase 8 was three lines. Executable plan: Implementation/Phase 8 implementation.md. Does not change retry limits, schema semantics, or public HTTP. -->

**Grok review (2026-08-24).** The original Phase 8 goal is correct, but it does not lock the order of RECEIVED-before-spend, what happens when `RetryPolicy.decide` returns retry/repair **before those loops exist**, or whether persist-after-success is in this phase. Without those, an implementer will steal Phase 9 sleep, Phase 10 repair, or Phase 11 HTTP. Depends on Phases 4–7; do not stub them inside the orchestrator.

#### Phase 8 in scope *(added by Grok, 2026-08-24)*

- `StructuredGenerationService.generate(command) -> GenerationResult | Failure` in `application/structured_generation.py`.
- One logical attempt. Happy-path metadata: `logical_attempts=1`, `provider_calls=1`, `validation_retries=0`, `provider_retries=0`, `repaired=false`.
- Resolve schema once; unknown/disabled fail before prompt and provider (FR-004).
- Write `RECEIVED` before the provider call; fail closed on that write (A-02 / FR-025).
- After a trusted model, `complete_success` up to three times with **no sleep**; if it still fails, `PERSISTENCE_ERROR` and **do not return** the payload.
- Classify every failure and call `RetryPolicy.decide` for the record — then **stop**. Do not execute `provider_retry` or `validation_repair`.
- Tests use fakes at owned ports (provider, prompt builder, repository, clock, ids, telemetry) plus the real Phase 7 pipeline for the three schema-success fixtures.

#### Phase 8 out of scope *(added by Grok, 2026-08-24)*

- Resilience wrapper, jitter, `Retry-After`, cancellation token → Phase 9.
- Repair prompts, second logical attempt, no-progress hash, 8 KiB cap → Phase 10.
- POST `/v1/generations` → Phase 11. The route stays 404.
- PostgreSQL / Alembic → Phase 12. Repository is a port + test fake.
- Returning `PROVIDER_RETRY_EXHAUSTED` / `VALIDATION_RETRY_EXHAUSTED` after a single attempt (those codes require a loop that actually retried).

#### Phase 8 contracts *(added by Grok, 2026-08-24)*

1. Canonical `data` comes from the validated Pydantic instance, never the provider mapping.
2. Orchestrator has no schema-name `if/elif`, no SDK, no SQL, no FastAPI types.
3. Repository events are metadata-only (no raw input/output/email).
4. Refusal/policy is not disguised as validation.

### Phase 9 — Provider Resilience

**Build:** transient retry wrapper, full jitter, 60-second deadline/cancellation, total call budget.  
**Learn:** retry safety, backoff, amplification.  
**Verify:** fake clock tests prove limits; non-retryable failures call provider once; deadline beats remaining retry counts.

<!-- Added by Grok (2026-08-24): Phase 9 expansion. Executable plan: Implementation/Phase 9 implementation.md. Backoff numbers were unspecified; locking them is implementation, not a product-limit change. -->

**Grok review (2026-08-24).** Phase 9 is the **provider retry domain only** (§13.1). The original text names jitter, deadline, and call budget but not the jitter formula, `Retry-After` parsing, where sleep lives, or how wrapper call counts surface in Phase 8 metadata. Those gaps would duplicate retries in the orchestrator or repair invalid JSON here.

#### Phase 9 in scope *(added by Grok, 2026-08-24)*

- `infrastructure/providers/resilience.py`: wrapper around inner `LLMProvider`.
- Retry only `rate_limit` / `timeout` / `unavailable`. Classify via `FailureClassifier`; `RetryPolicy.decide` remains **pure** (no sleep).
- Exponential **full jitter**: `uniform(0, min(8.0, 0.25 * 2**retry_index))` seconds; `retry_index` starts at 0. Integer-second `Retry-After` replaces jitter only when it fits the remaining deadline.
- Fake clock, fake RNG, injected `Sleeper`. Unit tests must not `time.sleep` for backoff.
- Deadline and total `provider_calls_remaining` beat remaining retry counts. Cancellation: no further inner calls; **do not** add a `CANCELLED` failure code.
- Exhaustion: `PROVIDER_RETRY_EXHAUSTED` with `cause_code` set to the last concrete provider code.

#### Phase 9 out of scope *(added by Grok, 2026-08-24)*

- Re-calling the provider because JSON/schema/business failed → Phase 10.
- POST `/v1/generations` → Phase 11.
- OpenAI SDK / HTTPX → Phase 6.
- HTTP-date `Retry-After` (integer seconds only in V1).
- Moving sleep into `domain/policies.py`.

#### Phase 9 contracts *(added by Grok, 2026-08-24)*

1. Max **2 provider retries per transient streak** (3 inner calls) unless remaining total call budget is smaller (cap 5 for a full request).
2. Same `ProviderRequest` on every inner retry (same messages, same provider schema).
3. Orchestrator metadata `provider_calls` / `provider_retries` equal **inner** counts; `logical_attempts` stays 1.
4. Auth error whose message contains `"timeout"` is **not** retried.

### Phase 10 — Validation Repair

**Build:** reason-aware repair loop, max two repairs, no-progress hash of canonical JSON plus issue codes, 8 KiB prior-output cap.  
**Learn:** corrective prompting, bounded cost, retry-domain separation.  
**Verify:** parse/schema/business repair scenarios; repeated signature stops early; total calls never exceed budget.

<!-- Added by Grok (2026-08-24): Phase 10 was three lines. Executable plan: Implementation/Phase 10 implementation.md. Does not change repair counts, call budget, or schema semantics. -->

**Grok review (2026-08-24).** The original Phase 10 goal is correct, but it does not lock when to emit `VALIDATION_RETRY_EXHAUSTED` versus keeping the concrete parse/schema/business code, whether truncation affects the no-progress hash, or that provider retries must stay in the Phase 9 wrapper. Without those, an implementer will `while invalid`, hash truncated prompts, or repair refusals.

#### Phase 10 in scope *(added by Grok, 2026-08-24)*

- Orchestrator executes `RetryAction.validation_repair` (Phase 8 only called `decide` and stopped).
- At most two repairs / three logical attempts. Each repair is a new logical attempt via `PromptBuilder.repair` (Phase 5 port — do not inline templates).
- A-10 signature: SHA-256 of uncapped canonical JSON (or raw parse payload if JSON did not parse) plus the sorted unique issue-code set. Repeated signature stops even if repairs remain.
- Prior output placed in the repair prompt is capped at **8192** UTF-8 bytes (configurable, hard bound below 100 KiB). Truncation does not change the hash.
- Repair issues capped at 20, path-then-code. No stack traces, source text, or provider bodies.
- Tests: parse / schema / business repair-to-success; identical invalid output; call budget and deadline beat remaining repairs.

#### Phase 10 out of scope *(added by Grok, 2026-08-24)*

- POST `/v1/generations` → Phase 11.
- A second prompt-builder implementation (Phase 5).
- Re-implementing provider jitter inside the repair `for` loop (Phase 9).
- New codes (`NO_PROGRESS`, `CANCELLED`). No-progress terminals use `VALIDATION_RETRY_EXHAUSTED` + `cause_code`.
- Returning exhausted when **no** repair ran (deadline / call budget / non-repairable): keep the concrete failure.

#### Phase 10 contracts *(added by Grok, 2026-08-24)*

1. Do not repair refusals, policy, provider auth, unknown/disabled schemas, persist errors, or all-non-repairable business issues.
2. `repaired=true` only on success with `validation_retries >= 1`. `logical_attempts` counts output attempts, not inner provider retries.
3. Earliest exhausted bound wins: deadline and the 5-call cap stop even if repairs remain.
4. Failure.issues stay on the exhausted object so Phase 11 can map public `details`.

### Phase 11 — Generation API

**Build:** POST endpoint, static API-key auth, per-process limits, stable errors (max 20 details), response metadata.  
**Learn:** transport/domain separation and HTTP semantics.  
**Verify:** OpenAPI and API contract tests cover every terminal category.

<!-- Added by Grok (2026-08-24): Phase 11 expansion. Executable plan: Implementation/Phase 11 implementation.md. Rate/concurrency numeric defaults were unspecified; locking them is implementation, not a new product limiter store. -->

**Grok review (2026-08-24).** Phase 11 is the HTTP adapter for Phases 8–10. The original text names auth, limits, and envelopes but not body `extra=forbid`, alias policy, FastAPI's default `detail` leak, whether `Idempotency-Key` is honored early, or limiter defaults. Phase 15 still owns production hardening and the multi-instance limiter write-up; this phase ships the first in-process limiter so FR-022 is not vacant.

#### Phase 11 in scope *(added by Grok, 2026-08-24)*

- `POST /v1/generations` thin route: HTTP ↔ `GenerationCommand` / `GenerationOutcome`. No retry logic in the handler.
- Static bearer auth already on `/v1/*` (A-05). Success body §14.2; errors §14.3 with `details` `{code, path}` only, cap 20.
- Request DTO `extra="forbid"`; `input` non-empty after trim; `provider`/`model` exactly `"default"`.
- Input UTF-8 > 100 KiB → 413 `PAYLOAD_TOO_LARGE` before the orchestrator.
- Per-process rate (default 60/min per key) and concurrency (default 8 per key). Both 429 `RATE_LIMITED_BY_GATEWAY`, `retryable: true`. No Redis (A-06).
- `RequestValidationError` remapped to the catalog envelope (no FastAPI `detail` array).
- OpenAPI/contract tests for every **reachable** terminal code.

#### Phase 11 out of scope *(added by Grok, 2026-08-24)*

- `Idempotency-Key` replay / AES-GCM / `IDEMPOTENCY_CONFLICT` → Phase 13. Header ignored; duplicate POSTs generate twice.
- PostgreSQL → Phase 12. Keep the repository port + test fake.
- Per-client schema allowlist / `FORBIDDEN` → default all callable schemas.
- Prometheus/OTel exporters → Phase 14.
- Production key hardening and multi-instance limiter documentation → Phase 15.

#### Phase 11 contracts *(added by Grok, 2026-08-24)*

1. Route does not import SDKs or contain schema-name branches. `X-Request-ID` equals JSON `request_id`.
2. Persist-fail-closed after a trusted model → 503 `PERSISTENCE_ERROR` with **no** `data`.
3. `INTERNAL_ERROR` public message is a catalog constant; never `str(exc)`.
4. Limiter map is keyed by a hash of the API key, not the raw secret. Unauthenticated traffic uses a separate `"unauthenticated"` bucket.

### Phase 12 — Persistence and Migrations

**Build:** PostgreSQL schema, repository, `RECEIVED`-before-spend, bounded success-write retries, fail-closed policy, retention metadata.  
**Learn:** audit modeling, migrations, privacy-aware persistence.  
**Verify:** migration and integration tests run against PostgreSQL; persist-after-success failure does not return the payload.

<!-- Added by Grok (2026-08-24): Phase 12 was three lines. Executable plan: Implementation/Phase 12 implementation.md. Metadata-only; no idempotency table. -->

**Grok review (2026-08-24).** The original Phase 12 goal is correct, but the Phase 4 port is thinner than §15, HMAC key material was unspecified, and `/health/ready` was deferred to Phase 16 in the Phase 11 plan. This expansion locks additive port fields, a dedicated input HMAC key, Alembic-only DDL, and `ping()` without stealing the ready route.

#### Phase 12 in scope *(added by Grok, 2026-08-24)*

- Alembic + SQLAlchemy 2 + psycopg: `generation_requests`, `generation_attempts`, `validation_failures`.
- `PostgresGenerationRepository` implementing `GenerationRepository`. Additive metadata fields (`client_id` as key hash, aliases, HMAC `input_fingerprint`, attempt kind/disposition).
- `GATEWAY_DATABASE_URL`, `GATEWAY_INPUT_HMAC_KEY` (32 bytes, not the idempotency key). Production requires both.
- Orchestrator fail-closed unchanged: RECEIVED before spend; `complete_success` failures do not return trusted JSON. Persist retries stay in the orchestrator — the adapter does not 3×3 retry.
- Retention settings + `purge_expired(now)`. No cron. Repository `ping()` for later readiness.

#### Phase 12 out of scope *(added by Grok, 2026-08-24)*

- `idempotency_records` / AES-GCM → Phase 13.
- Prometheus / OTel → Phase 14.
- `GET /health/ready` HTTP → Phase 16 (A-11 still: never probe the LLM).
- Raw content / diagnostic store (separate ADR).

#### Phase 12 contracts *(added by Grok, 2026-08-24)*

1. Never `create_all` on startup. Domain does not import SQLAlchemy.
2. No raw input/output/email in any column. Fingerprint is HMAC-SHA-256 hex.
3. Status transitions `RECEIVED → SUCCEEDED|FAILED|REJECTED` only.
4. Postgres tests are `@pytest.mark.postgres` and skip without `DATABASE_URL`.

### Phase 13 — Idempotency

**Build:** scoped key handling, request hash, concurrency coalescing, AES-GCM 24-hour TTL replay with a single env key.  
**Learn:** exactly-once illusion versus idempotent effects and privacy trade-offs.  
**Verify:** concurrent duplicates cause one generation; conflicts and expiry behave correctly.

<!-- Added by Grok (2026-08-24): Phase 13 expansion. Executable plan: Implementation/Phase 13 implementation.md. §14.7 names IDEMPOTENCY_CONFLICT; §12 omitted it — ADR-008 required. -->

**Grok review (2026-08-24).** Phase 4 forbade extra taxonomy codes; §14.7 already specified `409 IDEMPOTENCY_CONFLICT`. Implement the public contract and record ADR-008. Do not invent `CANCELLED` or rotation.

#### Phase 13 in scope *(added by Grok, 2026-08-24)*

- `idempotency_records` unique on `(client_id, endpoint, idempotency_key_hash)`.
- Optional `Idempotency-Key` (`^[A-Za-z0-9._-]{1,128}$`); bad charset → 422. Same key + different canonical body → 409. Same key + same body → replay.
- Concurrent same hash: one `IN_PROGRESS` owner; waiters poll until terminal or deadline (one generation).
- AES-256-GCM, 32-byte `IDEMPOTENCY_ENCRYPTION_KEY`, 12-byte nonce, AAD = client + request hash. 24h TTL then delete the **row** so the unique key can be reused; audit rows remain.
- Persist-fail 503 is what gets encrypted; never replay trusted `data` that was not durably SUCCEEDED.

#### Phase 13 out of scope *(added by Grok, 2026-08-24)*

- Key rotation (A-09). Redis. OTel counters (Phase 14 may add later).
- Storing plaintext bodies on `generation_requests`.

#### Phase 13 contracts *(added by Grok, 2026-08-24)*

1. Taxonomy becomes 24 codes: add only `IDEMPOTENCY_CONFLICT` (409, never retry, envelope retryable false).
2. Cross-client same header → two generations. Wrong AAD must not yield another tenant’s JSON.
3. Missing/short encryption key fails startup when generate is mounted.
4. Replay is byte-identical, including the original `request_id`.

### Phase 14 — Observability

**Build:** structured content-free logs, metrics, traces, dashboards/alert definitions.  
**Learn:** SLIs, cardinality, trace design, redaction.  
**Verify:** telemetry tests assert required fields and absence of sensitive fixtures.

<!-- Added by Grok (2026-08-24): Phase 14 expansion. Executable plan: Implementation/Phase 14 implementation.md. -->

**Grok review (2026-08-24).** Phase 14 is exporters + definitions, not a Grafana subscription. The `Telemetry` port already swallows failures; auto-instrumentation that captures HTTP bodies would violate FR-018.

#### Phase 14 in scope *(added by Grok, 2026-08-24)*

- JSON stdout logs with §16.1 keys; denylist raw input/output/Authorization/Idempotency-Key/provider bodies.
- Prometheus names **exactly** §16.2. Labels: schema, version, outcome, failure_code, provider, model, layer, issue_code, retry_domain — never request_id, client_id, or field path.
- OTel spans for **implemented** §16.3 layers; OTLP optional. Thin HTTP middleware (method/route/status only).
- `/metrics` outside `/v1`, unauthenticated (Phase 15 may restrict).
- `docs/operations/alerts.md` and `dashboards.md` (PromQL). Exporter down must not fail requests.

#### Phase 14 out of scope *(added by Grok, 2026-08-24)*

- Hosted Grafana/Tempo. LLM probe on ready. Logging repair prompts or trusted `data`.
- New failure codes.

#### Phase 14 contracts *(added by Grok, 2026-08-24)*

1. Domain/application call `Telemetry.emit` only; they do not import Prometheus or OTel.
2. Privacy tests fail if a fixture email/API key appears in caplog, `/metrics`, or span attributes.
3. `success_total` outcome is `first_attempt` \| `repaired`. Exhausted retries increment `retry_exhausted_total{retry_domain=...}`.

### Phase 15 — Security Hardening

**Build:** production static API-key configuration, per-process rate/concurrency limits, secret handling, secure defaults, scans. Document the multi-instance limiter limitation.  
**Learn:** threat modeling and layered controls.  
**Verify:** adversarial API/prompt tests and CI security checks pass.

<!-- Added by Grok (2026-08-24): Phase 15 was three lines. Executable plan: Implementation/Phase 15 implementation.md. Limiters already exist (Phase 11); this phase hardens defaults and documents A-06. -->

**Grok review (2026-08-24).** Phase 11 shipped per-process 60/min and concurrency 8. Phase 15 must not add Redis. Production must refuse placeholder keys. Optional schema allowlists emit existing `FORBIDDEN` (403). `/metrics` is locked down in production if Phase 14 mounted it.

#### Phase 15 in scope *(added by Grok, 2026-08-24)*

- Production boot policy: no empty/`dev-local-key`/short (<16) API keys; docs/OpenAPI stay off; no traceback in JSON.
- Secure headers; optional per-key schema allowlist (unset = all callable).
- Adversarial tests (injection, delimiter escape, oversize, discovery does not leak templates) with the **fake** provider.
- CI: pip-audit, secret scan, SBOM when practical.
- `docs/operations/multi-instance-limits.md` (N replicas × per-process caps).

#### Phase 15 out of scope *(added by Grok, 2026-08-24)*

- Redis, JWT/OIDC, Docker (Phase 16), goldens (Phase 17), changing retry budgets.
- Key rotation (A-09).

#### Phase 15 contracts *(added by Grok, 2026-08-24)*

1. 403 is authorization (allowlist miss), 401 is missing/wrong key.
2. Production `/metrics` is 404 unless `GATEWAY_METRICS_TOKEN` matches; live/ready stay open.
3. Do not log API keys. Do not rewrite Phase 5 templates without a failing adversarial test.

### Phase 16 — Production Packaging

**Build:** Docker image, non-root runtime, graceful shutdown, readiness, local compose stack.  
**Learn:** container lifecycle, connection draining, supply-chain basics.  
**Verify:** clean build, container smoke test, migrations, shutdown behavior.

<!-- Added by Grok (2026-08-24): Phase 16 expansion. Executable plan: Implementation/Phase 16 implementation.md. Replaces the current test that `/health/ready` is 404. -->

**Grok review (2026-08-24).** Ready was deferred from Phase 11/12 on purpose. This phase adds it and **must not** probe the LLM (A-11). Migrations stay a separate compose service, not `create_app`.

#### Phase 16 in scope *(added by Grok, 2026-08-24)*

- Non-root `python:3.12-slim` image; `docker-compose.yml` with Postgres + `alembic upgrade head` init + API.
- `GET /health/ready`: settings + registry + DB `ping()` when wired; 503 `{status, reason: database}` with no DSN; live still 200 if DB is down.
- Graceful shutdown drain **70s** (> 60s deadline).
- Smoke: build, migrate, live, ready, `GET /v1/schemas` — **no** live OpenAI key.

#### Phase 16 out of scope *(added by Grok, 2026-08-24)*

- Kubernetes. `create_all` on startup. Provider smoke (Phase 17). Portfolio README (Phase 18).

#### Phase 16 contracts *(added by Grok, 2026-08-24)*

1. Ready is unauthenticated. Provider down + DB up → ready 200.
2. `test_ready_is_absent` is replaced, not left as 404.
3. API workers do not race migrations; one migrate job runs first.

### Phase 17 — Evaluation and Resilience Validation

**Build:** golden set, opt-in provider smoke suite, load/fault tests, runbooks.  
**Learn:** output-quality measurement and incident response.  
**Verify:** agreed reliability thresholds and worst-case retry amplification are documented from evidence.

<!-- Added by Grok (2026-08-24): Phase 17 expansion. Executable plan: Implementation/Phase 17 implementation.md. Phase 1 schema JSON fixtures are not source goldens. -->

**Grok review (2026-08-24).** Correctness stays with fakes. Live smoke is a cap of **three** calls per session and is deselected by default. Do not raise retry limits because goldens fail. Cite Phase 9/10 tests for amplification instead of forking the orchestrator.

#### Phase 17 in scope *(added by Grok, 2026-08-24)*

- ≥10 **source-text** goldens per schema with invariant expectations + scripted fake payloads for deterministic pytest.
- `pytest.mark.provider` smoke (one happy live call per schema, hard cap 3); default `pytest` excludes it.
- Fault/load **evidence** (`docs/operations/resilience-evidence.md`) using fakes; mark slow load separately.
- Runbooks: provider outage, persist-fail-closed, validation spike, retry storm.

#### Phase 17 out of scope *(added by Grok, 2026-08-24)*

- Source-grounding issue codes (A-01). Fine-tuning. Changing 5/3/2/60 budgets without ADR.
- Phase 18 Q&A and demo script.

#### Phase 17 contracts *(added by Grok, 2026-08-24)*

1. Default CI never hits the network for an LLM.
2. Live asserts schema/business invariants, not exact prose.
3. Invented-but-schema-valid fields remain V1-accepted; fix prompts, not validators.

### Phase 18 — Documentation and Portfolio Demo

**Build:** README, API examples, ADRs, operations docs, learning notes, Q&A, demo script.  
**Learn:** explain decisions and limitations clearly.  
**Verify:** a new developer can run, test, and explain the system from documentation.

<!-- Added by Grok (2026-08-24): Phase 18 was three lines. Executable plan: Implementation/Phase 18 implementation.md. Original V1 sequence **ends here**. -->

**Grok review (2026-08-24).** The README is still Phase 0 text. This phase rewrites the front door to match what actually shipped, writes ADRs only as `accepted` when code matches, and keeps `Learning/` from becoming a paste of this file.

#### Phase 18 in scope *(added by Grok, 2026-08-24)*

- Current README (setup, auth, three schemas, generate example, tests, V1 limitations: A-01, A-02, A-06).
- `docs/api/examples.md`, `docs/decisions/` for **shipped** ADR-001–016, operations index, timed `docs/demo/script.md` that does **not** require a live OpenAI key by default.
- `Learning/` per §20–§21 in the learner’s words.

#### Phase 18 out of scope *(added by Grok, 2026-08-24)*

- New routes, providers, Redis, goldens, Docker (those have their own phases).
- Marking ADRs `accepted` for unbuilt work.
- Implementing features so a demo screenshot looks complete.

#### Phase 18 contracts *(added by Grok, 2026-08-24)*

1. Docs must match the tree: if `/health/ready` is still 404, do not document it as shipped.
2. Examples use synthetic PII only.
3. No new runtime dependencies.

### Phase 19 — V1 Definition of Done Sign-off *(added by Grok, 2026-08-24)*

**Not in the original §22 list.** Close-out only. Executable plan: `Implementation/Phase 19 implementation.md`.

**Build:** `docs/v1-definition-of-done.md` mapping every §23 / §2.3 bullet to `met` / `partial` / `gap` with pytest/doc evidence.  
**Learn:** generate-returns-JSON is not Done (§23 Explicitly Not Done).  
**Verify:** gaps name the owning phase; this PR does not implement those gaps.

Do not change retry limits, schemas, or privacy to tick a box.

### Phase 20 — Post-V1 Backlog and Handoff *(added by Grok, 2026-08-24)*

**Not in the original §22 list.** Documentation of non-work. Executable plan: `Implementation/Phase 20 implementation.md`.

**Build:** `docs/v2-backlog.md` (every §2.2 non-goal + deferred ops) and `docs/handoff.md`.  
**Learn:** a backlog row is not permission to build.  
**Verify:** the PR contains **no** `src/` product code; AGENTS.md does not say “next: Redis.”

### Phase 21 — Opening a V2 Charter *(added by Grok, 2026-08-25)*

**Not in the original §22 list.** Governance only. Executable plan: `Implementation/Phase 21 implementation.md`.

Phase 20 said V1 has no Phase 21. This optional phase is **how a V2 may be opened**, not V2 itself.

**Build:** `docs/v2-charter.md` — gates (backlog id, ADR, amendment if A-xx conflicts, tests, privacy) before any V2 code. First slice left **TBD** (human fills; agents must not pick Redis).  
**Learn:** `/v1` stays compatible; breaking transport is `/v2`. Retry/schema/privacy still need an ADR.  
**Verify:** docs-only PR; no adapters, no `/v2` routes.

### Phase 22 — Released Schema Evolution Playbook *(added by Grok, 2026-08-25)*

**Not in the original §22 list.** Procedure for §9.3 / §4.4. Executable plan: `Implementation/Phase 22 implementation.md`.

**Build:** `docs/schema-evolution.md` checklist to add a numeric schema version **without** editing released v1 modules.  
**Learn:** HTTP `/v1` ≠ schema `"2"`. `latest_version` is numeric among non-disabled (A-08).  
**Verify:** default production registry still the three V1 keys; no invented `invoice_extraction` v2 fields in this phase.

A real new schema version is a **separate approved slice**, not this playbook. There is **no product Phase 23** in V1.

---

## 23. Definition of Done

Project 03 is done only when:

### Product

- All three V1 schemas are discoverable and usable through the same endpoint.
- Successful responses contain only canonical Pydantic-serialized data.
- Every controlled failure uses the documented stable envelope.
- Validation and provider retries are observably separate.

### Correctness

- Schema, business, registry, parser, classifier, and retry tests cover boundaries.
- Invoice arithmetic uses `Decimal` and cross-field tests.
- Source-grounding issue codes are not implemented.
- Maximum logical attempts, provider calls, persist retries, and the 60-second deadline are proven by tests.
- Old schema behavior is protected by snapshots and compatibility tests.

### Production Readiness

- Static API-key authentication, authorization policy, per-process rate/concurrency limits, payload limits, 60-second deadlines, cancellation, AES-GCM idempotency, and graceful shutdown work.
- Migrations apply to an empty PostgreSQL database.
- Required audit records are durable under the documented fail-closed policy.
- Logs/traces contain no test PII or raw payloads.
- Dashboards distinguish first-attempt, repaired, provider, and terminal outcomes.
- Security, dependency, secret, and container scans pass within policy.

### Delivery

- Unit, integration, contract, golden, migration, and container smoke suites pass in CI.
- Real-provider tests are opt-in, bounded, tagged, and documented.
- README, API examples, ADRs, runbooks, learning path, and questions/answers are complete.
- The learner can explain the trust chain, retry separation, versioning, privacy model, and major trade-offs without reading the implementation.

### Explicitly Not Done

The project is not done merely because the happy-path endpoint returns JSON, Pydantic accepts one example, or a provider SDK advertises structured output.

---

## 24. ADR Candidates

Create ADRs as decisions are implemented. Initial candidates:

| ADR | Decision candidate | Proposed direction |
|---|---|---|
| ADR-001 | Service scope | Reusable gateway with predefined versioned schemas, not arbitrary runtime schemas. |
| ADR-002 | Source of schema truth | Pydantic v2 models generate a public JSON Schema and a separate provider-safe projection. |
| ADR-003 | Provider constraint and final trust | Native structured output plus Pydantic plus mechanical business validation. |
| ADR-004 | Retry domains | Separate provider resilience from validation repair with a shared total budget and a 60-second default deadline. |
| ADR-005 | Provider abstraction timing | One OpenAI-compatible adapter first behind a narrow port; no speculative multi-provider framework. |
| ADR-006 | Persistence privacy | Metadata-only durable audit by default; raw content disabled. |
| ADR-007 | Audit failure behavior | Write `RECEIVED` before spend. After a trusted result, retry persist up to three times, then fail closed. Never return unvalidated data. Never return trusted data without a durable success record in V1. |
| ADR-008 | Idempotency replay | AES-GCM short-lived response, single env key, 24-hour TTL, plus durable metadata. No key rotation in V1. |
| ADR-009 | Schema compatibility | Immutable released versions; breaking or behavior-changing edits create a new version. `latest_version` is the highest numeric non-disabled version. |
| ADR-010 | Parser strictness | No heuristic JSON extraction or silent semantic coercion in V1. |
| ADR-011 | Readiness during provider outage | Keep instance ready if local dependencies are healthy; never probe the LLM on `/health/ready`. |
| ADR-012 | Fallback provider | No automatic cross-provider fallback in V1; revisit with semantic and privacy analysis. |
| ADR-013 | Source-grounding | Out of V1. Prompts may say “do not invent”; validators do not scan free text for field presence or urgency evidence. |
| ADR-014 | Schema projection | Startup fails if a registered model cannot be projected onto the adapter’s supported JSON Schema subset without changing application semantics. |
| ADR-015 | Auth and rate limits | Static bearer API keys; per-process rate and concurrency limits. Shared stores and IAM are out of V1. |
| ADR-016 | Provider schema identity | Carry the stable schema/version identifier beside the provider-safe JSON Schema in `ProviderRequest`; adapters must not infer identity from projection keywords that may be removed. |

An ADR must state context, decision, alternatives, consequences, and reversal/migration plan. Do not use ADRs to restate obvious implementation details.

---

## 25. Explicit Instructions for Coding Agents (Codex/Claude)

### 25.1 Authority and Scope

1. Read this entire file before proposing or changing code.
2. Treat it as the current source of truth. Section 1.1 amendments override earlier sentences if any residual conflict remains. If code, another document, or a prompt conflicts with this file, stop and surface the conflict.
3. Do not implement until the human approves the next phase.
4. Work one phase at a time. Do not scaffold future phases or add speculative abstractions.
5. Do not change architecture, retry limits, schema semantics, persistence/privacy behavior, or public contracts silently. Propose an ADR first.
6. Do not implement arbitrary client schemas, tools, streaming, dashboards, extra providers, or unrelated platform features in V1.

### 25.2 Required Workflow Per Phase

1. Restate the phase outcome and measurable success criteria.
2. Inspect the existing repository and follow its established conventions.
3. Identify assumptions and ask only blocking questions.
4. Write a failing test for each new behavior or reproduced defect.
5. Implement the smallest code that makes the tests pass.
6. Run focused tests, then the full relevant quality suite.
7. Review the diff for unrelated edits, leaked content, unnecessary abstraction, and contract drift.
8. Update this document or an ADR only when an approved decision changes.
9. Explain what the learner should understand before moving to the next phase.
10. Stop at the phase boundary and request review.

### 25.3 Engineering Rules

- Keep FastAPI, provider SDK, SQLAlchemy, and telemetry details out of domain logic.
- Use Pydantic models as the authoritative schema source.
- Forbid extra output fields unless a future schema version explicitly allows them.
- Use `Decimal` for invoice money and explicit rounding rules.
- Implement only mechanical business validators in V1. Do not add source-grounding issue codes.
- Project provider JSON Schema at startup; do not send raw Pydantic schema to the adapter.
- Never return provider payloads before final validation.
- Never catch `Exception` and generically retry. Classify first.
- Never combine provider retries and validation retries into one counter.
- Never retry without call-count, attempt-count, and deadline bounds.
- Never log or persist raw inputs/outputs by default.
- Never use request IDs, client IDs, free text, or validation paths as metric labels.
- Never hardcode secrets or live provider credentials in tests.
- Prefer fakes at owned interfaces; mock third-party SDKs only in adapter contract tests.
- Keep changes surgical. Do not refactor unrelated code.
- Favor standard library and existing dependencies; justify every new dependency.
- Preserve older schema versions exactly after release.

### 25.4 Verification Rules

Before claiming a phase complete, provide fresh evidence for:

- focused behavior tests;
- full unit/integration/contract suites relevant to the phase;
- formatting, linting, and type checking;
- migration verification when persistence changes;
- OpenAPI/contract snapshot checks when the API changes;
- privacy assertions when logs, persistence, prompts, or telemetry change;
- a concise requirement-by-requirement checklist against this file.

Do not claim success based on code inspection, a partial test, or provider documentation alone.

### 25.5 Learning-First Rule

The coding agent is a teacher and implementation partner, not a replacement for understanding. At each checkpoint, explain:

- the problem solved;
- why this boundary/design was chosen;
- one simpler alternative and why it is insufficient here;
- the main failure modes;
- how the tests demonstrate the behavior;
- how the production metrics would reveal a regression.

If the learner cannot explain the change, pause before starting the next phase.

---

## 26. Final Design Summary

```text
Client chooses predefined schema version
        ↓
Gateway authenticates (static API key), limits (per process), and resolves registry entry
        ↓
RECEIVED audit row is written (or fail closed)
        ↓
Gateway builds trusted schema-first prompt
        ↓
OpenAI-compatible adapter requests native structured output
using the provider-safe JSON Schema projection (temperature 0)
        ↓
Strict parse → Pydantic validation → mechanical business validation
        ↓
Valid: persist success (bounded retries) → canonical trusted JSON
Invalid: typed classification → bounded reason-aware repair
Provider fault: separate bounded resilience retry
        ↓
Metadata audit + content-free telemetry
        ↓
Stable success or controlled error
```

The essential invariant is simple:

> **No application receives model-generated data from this gateway unless the exact requested schema version and its mechanical business rules have accepted it, and the success audit record is durable.**
