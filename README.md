# Structured Output Gateway

A FastAPI service that returns model JSON only after a strict parse, a Pydantic check, and a business-rule check have all passed.

**Merge last.** This page describes the code on `main`, including the merged provider, database, retry, and deadline work (#11, #12, #15, #16). Other pull requests are still open. They are not described here as current behavior. Merge this README after those, then fix any sentence they change.

[![CI](https://github.com/pranjulya/validated-JSON-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/pranjulya/validated-JSON-agent/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[What you will learn](#what-you-will-learn) ·
[Quick start](#quick-start) ·
[Run without a paid key](#run-without-a-paid-key) ·
[How validation works](#how-validation-works) ·
[API](#api) ·
[Configuration](#configuration) ·
[Tests](#tests) ·
[Troubleshooting](#troubleshooting)

---

## What you will learn

This repo is a small gateway you can run on a laptop and read in an afternoon. The code is the lesson.

* **Parse untrusted model text** into exactly one JSON object. Empty output, `NaN`, `Infinity`, and a non-object root are rejected. A leading markdown fence is stripped first (`src/structured_output_gateway/application/parser.py`).
* **Use a Pydantic model as the contract**, then publish that model as JSON Schema for callers and as a provider-safe projection for OpenAI `response_format` (`domain/schemas/`, `domain/schema_projection.py`).
* **Write business rules a schema cannot express.** Invoice money is checked with `Decimal` (line total, subtotal, and total, with a `0.01` tolerance). A `security` support ticket must be `high` or `urgent` (`domain/validators/`).
* **Repair inside a budget, then stop.** A failed check is sent back as issue codes. The loop stops after the configured repair budget, when the same failure signature repeats, when the deadline passes, or when the provider-call cap is hit (`application/orchestrator.py`, `domain/policies.py`).
* **Retry transient provider failures separately** when a real OpenAI key is configured. `ResilientProviderWrapper` retries HTTP 429, timeouts, and unavailable responses with jittered backoff (`infrastructure/providers/resilience.py`). That path is not used by the offline demo provider.
* **Put an HTTP edge in front of that loop:** a bearer allowlist, a 100 KiB cap on the UTF-8 size of `input`, request ids, and an optional idempotency replay (`api/routes/generations.py`).
* **Audit the request.** On startup the app opens `DATABASE_URL` (SQLite file by default, PostgreSQL in Compose) and writes metadata only. `demo.py` and the tests use the in-memory repository instead.

---

## The problem

A model often returns something that looks like JSON and is still wrong: a missing field, a string where a number belongs, or an invoice whose line items do not add up to the total. Calling code that does `json.loads` and hopes will store that object.

This gateway sits between the caller and the model.

1. It asks the provider for JSON that matches a registered schema (`customer_profile`, `invoice_extraction`, or `support_ticket`, each at version `1`).
2. It parses the text itself. A `parsed_json` dict supplied by the provider is accepted as-is and is not run through the strict parser.
3. It validates the object with the Pydantic model (`extra="forbid"`).
4. It runs the business validator for that schema.
5. It returns the canonical object from `model_dump(mode="json")` only when every step passed. The audit row is written before the provider call and updated after success or failure.

You do not post your own JSON Schema. Three schemas ship in the registry.

---

## Quick start

You need `git`, `make`, and [uv](https://github.com/astral-sh/uv). `make install` creates `.venv` with CPython 3.12 and installs the package with the `dev` extra. `requires-python` is `>=3.12`. uv downloads an interpreter if 3.12 is not already installed. A second `make install` fails, because `uv venv` will not replace an existing `.venv`. Reuse the venv (see [Troubleshooting](#troubleshooting)).

`uv.lock` is in the repo. `uv sync --all-extras` is an alternative install. The commands below use the Makefile.

```bash
git clone https://github.com/pranjulya/validated-JSON-agent.git
cd validated-JSON-agent
make install
cp .env.example .env
make test
make demo
```

The directory name is `validated-JSON-agent`. `cd validated-JSON-Agent` fails on a case-sensitive filesystem.

`cp .env.example .env` is enough. The example file's `API_KEYS` line is comma-separated, and that form loads. `make test` and `make demo` also pass when no `.env` file exists. Copy the example when you want the server to use the keys and the SQLite path in it.

A JSON array is not parsed as JSON. `API_KEYS='["k1","k2"]'` is split on commas, so the allowlist entries are the bracketed fragments, not `k1` and `k2`.

Activate the venv in this shell with `. .venv/bin/activate`. `/bin/sh` has no `source` command.

### Start the server

```bash
make dev
```

`make dev` runs uvicorn with reload on `http://127.0.0.1:8000`. It does not read `HOST` or `PORT`. With `.env.example` copied, `APP_ENV` is `development`, `OPENAI_API_KEY` is empty, and the server uses the offline demo provider. With no `.env`, the allowlist is still the two default keys in `config.py`, and `OPENAI_API_KEY` stays the placeholder `mock-openai-key`, which also selects the demo provider.

```bash
curl -sS http://127.0.0.1:8000/health/live
# {"status":"alive","version":"1.0.0"}

curl -sS http://127.0.0.1:8000/health/ready
# {"status":"ready","version":"1.0.0","schemas_loaded":3,"database":"connected"}

curl -sS http://127.0.0.1:8000/v1/schemas \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

`/health/ready` is unauthenticated. It checks that the registry is non-empty, then pings the repository. The process that `make dev` starts uses `SQLAlchemyGenerationRepository`, so a successful ping reports `"database": "connected"`. The in-memory repository, used by `demo.py` and the HTTP tests, reports `"database": "in_memory"`. Readiness never calls the model provider. If the database ping fails, the handler returns 503 `not_ready` with reason `Audit database unreachable.`

Interactive docs (no auth) are at <http://127.0.0.1:8000/docs> and <http://127.0.0.1:8000/redoc>.

---

## Run without a paid key

Two offline paths exist. They are not the same provider.

`make demo` and `python demo.py` need no API key. They call `StructuredGenerationService` with `MockProvider` and an in-memory repository, print four scripted scenarios, and exit. There is no prompt to type into.

| Scenario | What it shows |
| :--- | :--- |
| 1 | `customer_profile:1` accepts a well-formed object on the first attempt |
| 2 | An invoice whose `total` is `999.00` fails `INVOICE_TOTAL_MISMATCH`. A second scripted response corrects it to `385.00`, and the service returns `repaired: true` |
| 3 | The prompt builder wraps the user text in `<source_text>` tags. The mock returns a normal profile. That does not prove a live model will ignore other instructions inside the text. Tags inside the user text are not rewritten |
| 4 | The registry lists `customer_profile`, `invoice_extraction`, and `support_ticket`, each at version `1` |

`make test` does not call OpenAI. The HTTP tests inject `MockProvider` except for one test that uses `DemoProvider`.

**`POST /v1/generations` uses `DemoProvider` when no real key is configured.** `PROVIDER_MODE=auto` (the default) selects it when `OPENAI_API_KEY` is empty or one of `mock-key`, `mock-openai-key`, or `your-openai-api-key-here`. `DemoProvider` is a regex extractor, not an LLM. Unparseable input becomes `{}`, which fails schema validation and ends as `VALIDATION_RETRY_EXHAUSTED`.

This request is what the demo provider returns for a well-formed invoice. `request_id` is the `X-Request-ID` you sent, or `req_` plus 16 hex characters when you omit that header.

```bash
curl -sS -X POST http://127.0.0.1:8000/v1/generations \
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

Input that the regex cannot parse, such as `no data` for `customer_profile`, returns 422 `VALIDATION_RETRY_EXHAUSTED`.

Set `OPENAI_API_KEY` to a real key from <https://platform.openai.com/api-keys> when you want the OpenAI adapter. `PROVIDER_MODE=openai` forces that adapter even if the key is empty, and the call will fail upstream. `PROVIDER_MODE=mock` forces `DemoProvider` even when a real key is set. OpenAI bills each upstream completion. The model name sent upstream is `DEFAULT_MODEL_ALIAS` (`gpt-4o-mini`) when the JSON body omits `model` or sets it to `default`. Any other string is sent as the model name.

Health, schema discovery, and `/metrics/` do not call the provider.

---

## How validation works

```text
client JSON  { schema_name, schema_version, input }
        |
        v
bearer allowlist
UTF-8 size of input <= MAX_PAYLOAD_BYTES
input is not blank
        |
        v
audit RECEIVED row (SHA-256 of the input, not the input text)
  make dev: SQLAlchemy repository from DATABASE_URL
  demo.py and tests: in-memory repository
        |
        v
PromptBuilder
  system rules + user text inside <source_text> ... </source_text>
        |
        v
provider.generate
  no real key: DemoProvider (regex, no network)
  real key:    ResilientProviderWrapper around the OpenAI adapter
  demo.py:     MockProvider (scripted text)
        |
        v
1. Parse          one JSON object (skipped when the provider already passed a dict)
        | fail
        v
2. Pydantic       extra fields forbidden, types and bounds
        | fail
        v
3. Business rules invoice arithmetic, security-ticket priority, non-empty name
        |
        +-- any of 1-3 fail, issue is repairable, signature is new, budget remains
        |       |
        |       +--> repair prompt with issue code, path, and message
        |            (counts as a validation retry, then back to the provider)
        |
        v
all three pass
  canonical model_dump(mode="json")
  success row
  HTTP 200
```

The route builds the repair budget from settings:

| Stop condition | Where it is set | Default |
| :--- | :--- | :--- |
| Wall clock since the budget was created | `REQUEST_DEADLINE_SECONDS` | 60 seconds |
| Validation repairs already used | `MAX_VALIDATION_REPAIRS` | 2 |
| Logical attempts already used | `RetryBudget.max_logical_attempts`, not an environment variable | 3 (first call plus two repairs) |
| Provider calls already counted by the orchestrator | `MAX_TOTAL_PROVIDER_CALLS` | 5 |
| Same failure signature as the previous attempt | SHA-256 of the canonical JSON (or the raw text) plus the sorted issue codes | — |

`MAX_PROVIDER_RETRIES` (default 2) is passed only to `ResilientProviderWrapper`. The orchestrator does not retry a failed provider response itself. Wrapper retries are extra HTTP calls and are not added to `metadata.provider_calls`. The JSON field `metadata.provider_retries` stays `0`. A transient failure that survives the wrapper is returned as that provider code (`PROVIDER_RATE_LIMIT`, `PROVIDER_TIMEOUT`, or `PROVIDER_UNAVAILABLE`), not as `PROVIDER_RETRY_EXHAUSTED`. Auth failures and other non-transient provider errors are not retried.

Raising `MAX_VALIDATION_REPAIRS` above 2 does not add repairs, because logical attempts still stop at 3. Lowering it does stop the loop sooner.

The parser (`application/parser.py`):

* returns a provider-supplied `parsed_json` dict without parsing it again
* rejects empty or whitespace-only text (`EMPTY_OUTPUT`)
* if the trimmed text starts with a markdown fence, removes that opening fence (an optional `json` tag included) and removes a closing fence when it is the end of the text
* rejects the tokens `NaN`, `Infinity`, and `-Infinity` (`MALFORMED_JSON_SYNTAX`)
* requires the root to be an object (`INVALID_ROOT_TYPE` for an array or a scalar)
* surfaces other `json.loads` failures as `MALFORMED_JSON_SYNTAX`

It does not reject duplicate object keys, a nesting depth, or a number that overflows to a non-finite float. It does not look at `finish_reason`. A truncated completion that is still valid JSON is accepted.

Pydantic models use `extra="forbid"` and strip surrounding whitespace on strings. Invoice quantities are decimal strings with at most 3 fractional digits and must be greater than zero. Invoice money fields are decimal strings with at most 2 fractional digits and must be zero or greater. Currency must match `^[A-Z]{3}$`. `age` is `int | None` with bounds 0 through 130. These models use Pydantic's default validation, not a separate strict-mode pass.

Business checks that run after the model accepts the object:

| Schema | Issue code | Rule |
| :--- | :--- | :--- |
| `customer_profile:1` | `CUSTOMER_NAME_EMPTY` | name still empty after trim |
| `invoice_extraction:1` | `INVOICE_LINE_TOTAL_MISMATCH` | `line_total` differs from `quantity * unit_price` by more than `0.01` (`ROUND_HALF_UP` to cents) |
| `invoice_extraction:1` | `INVOICE_SUBTOTAL_MISMATCH` | `subtotal` differs from the sum of line totals by more than `0.01` |
| `invoice_extraction:1` | `INVOICE_TOTAL_MISMATCH` | `total` differs from `subtotal + tax` by more than `0.01` |
| `support_ticket:1` | `SECURITY_TICKET_PRIORITY_TOO_LOW` | `category` is `security` and `priority` is not `high` or `urgent` |

When the repair budget stops on a validation failure, the HTTP code is `VALIDATION_RETRY_EXHAUSTED` (422). The `details` array carries the last issue codes. Parse and schema failures are not returned as their own top-level codes after the loop finishes. The message is `The service could not produce trusted output matching the requested schema and business rules.`

An invoice repair message looks like `Declared total (999.00) does not match subtotal (350.00) + tax (35.00) = 385.00.`

---

## API

`/v1/*` requires `Authorization: Bearer <key>`. The key must be in `API_KEYS`. With no `.env`, and with `APP_ENV` left at `development`, the allowlist is `sk-gateway-demo-key-12345` and `sk-gateway-prod-key-67890`. Those strings are the defaults in source. They are fine on localhost. Do not expose this port. `APP_ENV=production` refuses to start while either published demo key, or the published AES key, is still configured.

The id stored with an idempotency record is `client_` plus the first 8 characters of the bearer token. Both default keys start with `sk-gatew`, so they share one cache.

| Method and path | Auth | Calls the provider | What you get |
| :--- | :---: | :---: | :--- |
| `GET /health/live` | no | no | `{"status":"alive","version":"1.0.0"}` |
| `GET /health/ready` | no | no | schemas loaded, plus `"database": "connected"` or `"in_memory"` |
| `GET /v1/schemas` | bearer | no | the three callable schemas |
| `GET /v1/schemas/{name}/versions/{version}` | bearer | no | title, lifecycle, JSON Schema, examples |
| `POST /v1/generations` | bearer | yes | validated object, or an error envelope |
| `GET /metrics` | no | no | redirect to `/metrics/` |
| `GET /metrics/` | no | no | Prometheus text, including `structured_generation_*` and the default `python_*` collectors |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | no | no | generated API docs |

Every response that passes the request-id middleware includes `X-Request-ID`. The middleware uses the `X-Request-ID` header you sent, or `req_` plus 16 hex characters.

`structured_generation_*` collectors are created when `metrics.py` is imported. A generation that reaches the orchestrator increments them. An idempotent replay returns before the orchestrator, so it does not.

### List schemas

```bash
curl -sS http://127.0.0.1:8000/v1/schemas \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

The body is `{"schemas": [ ... ]}` with one object per name. Each object has `name`, `versions`, `latest_version`, and `lifecycles`. The shipped versions are all `active`, and `latest_version` is `"1"`.

Missing header:

```json
{
  "error": {
    "code": "AUTHENTICATION_FAILED",
    "message": "Missing Authorization header.",
    "request_id": "req_example",
    "retryable": false,
    "details": []
  }
}
```

HTTP 401. A key that is not on the allowlist uses the message `Provided API key is not authorized.` A header that is not `Bearer <key>` uses `Invalid Authorization format. Expected 'Bearer <key>'.`

### Describe one schema version

```bash
curl -sS http://127.0.0.1:8000/v1/schemas/customer_profile/versions/1 \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

The body includes `schema_name`, `schema_version`, `title` (`Customer Profile Extraction`), `description`, `lifecycle` (`active`), `max_output_tokens` (`1000`), `json_schema`, and `examples`. The registered example output is:

```json
{ "name": "John Smith", "email": "john@example.com", "age": 35 }
```

`invoice_extraction` version `1` allows up to 3000 output tokens. `support_ticket` version `1` allows 1500. A positive-integer version that is not registered, such as `9`, returns 404 `SCHEMA_NOT_FOUND`. A version that is not a positive integer string fails while the key is built and becomes 500 `INTERNAL_ERROR`.

### Generate

Request fields:

| Field | Required | Meaning |
| :--- | :---: | :--- |
| `schema_name` | yes | `customer_profile`, `invoice_extraction`, or `support_ticket` |
| `schema_version` | yes | `"1"` |
| `input` | yes | source text. Blank text is 422. UTF-8 length over `MAX_PAYLOAD_BYTES` is 413 |
| `provider` | no | default `"default"`. Stored on the audit row. The HTTP app has one live provider, chosen by `PROVIDER_MODE` and `OPENAI_API_KEY` |
| `model` | no | default `"default"`, which the OpenAI adapter sends as `DEFAULT_MODEL_ALIAS`. Any other string is sent as the model name. `DemoProvider` ignores it |

The success body for a customer profile has the same shape as the invoice example above. The tests produce one by swapping in `MockProvider` with `{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}`. `make dev` with the demo provider will not return that object unless the input text matches the regex (a capitalized name and an email).

`support_ticket:1` fields are `title` (5–200 characters), `category` (`billing`, `technical`, `account`, `security`, `other`), `priority` (`low`, `medium`, `high`, `urgent`), and `description` (10–4000 characters).

Other bodies:

| Request | HTTP | Code |
| :--- | :---: | :--- |
| `input` whose UTF-8 size is greater than `MAX_PAYLOAD_BYTES` (102400) | 413 | `PAYLOAD_TOO_LARGE` |
| `input` is whitespace | 422 | `REQUEST_VALIDATION_ERROR` (`Input text cannot be empty or whitespace.`) |
| body omits `schema_version` or `input` | 422 | `REQUEST_VALIDATION_ERROR` (`Request body failed validation.`), details `REQUEST_FIELD_INVALID` |
| `schema_name` `nope` and `schema_version` `"1"` | 404 | `SCHEMA_NOT_FOUND` |

There is no separate raw-body cap in this service beyond what the ASGI server already does. Only the UTF-8 size of the `input` field is checked against `MAX_PAYLOAD_BYTES`.

### Idempotency

Send `Idempotency-Key` when a client retry must not call the provider twice.

* Same key, same `client_` prefix, and the same JSON body: 200, header `X-Idempotent-Replay: true`, and the stored body. The provider is not called again.
* Same key and a different body: 409 `IDEMPOTENCY_CONFLICT` (`Idempotency key was reused with a different request payload.`).
* The stored body is AES-GCM ciphertext (12-byte nonce plus ciphertext, base64). No associated data is bound to the tag. The key is `IDEMPOTENCY_ENCRYPTION_KEY`, a 64-character hex string (32 bytes). The default in source and in `.env.example` is public. `APP_ENV=production` refuses that default.
* Records carry a 24-hour expiry. A read past `expires_at` misses. `make dev` stores rows in the database from `DATABASE_URL` (a SQLite file `./gateway.db` unless you change it). `demo.py` stores them in process memory.

`X-Correlation-ID` is copied onto the outbound provider request. It is not a field in the JSON response.

### Failure codes you can hit

`domain/failures.py` defines more codes than the running loop raises. `RATE_LIMITED_BY_GATEWAY` is never raised. `PROVIDER_RETRY_EXHAUSTED` is not what the orchestrator returns. `FORBIDDEN` and `CONTENT_POLICY_ERROR` are not raised by the routes in this tree.

| Code | HTTP | When the running process returns it |
| :--- | :---: | :--- |
| `AUTHENTICATION_FAILED` | 401 | missing header, bad scheme, or unknown key |
| `PAYLOAD_TOO_LARGE` | 413 | `input` larger than `max_payload_bytes` |
| `REQUEST_VALIDATION_ERROR` | 422 | FastAPI rejects the body, or `input` is blank |
| `SCHEMA_NOT_FOUND` | 404 | name or positive-integer version is not registered |
| `SCHEMA_VERSION_DISABLED` | 409 | a registered version whose lifecycle is `disabled`. The three shipped versions are `active` |
| `IDEMPOTENCY_CONFLICT` | 409 | idempotency key reused with a different body |
| `PROVIDER_AUTH_ERROR` | 502 | OpenAI returns 401 or 403. The demo provider does not return this |
| `PROVIDER_BAD_REQUEST` | 502 | the provider returns some other non-success that is not transient |
| `PROVIDER_RATE_LIMIT` | 503 | the provider returns 429 after the wrapper's retries |
| `PROVIDER_UNAVAILABLE` | 503 | the provider returns 500, 502, 503, or 504, or the connection fails, after the wrapper's retries |
| `PROVIDER_TIMEOUT` | 504 | the HTTP client times out, after the wrapper's retries |
| `PROVIDER_REFUSAL` | 422 | the provider message has `refusal` set |
| `VALIDATION_RETRY_EXHAUSTED` | 422 | parse, schema, or business checks still fail when the repair budget stops |
| `DEADLINE_EXCEEDED` | 504 | `REQUEST_DEADLINE_SECONDS` elapses |
| `PERSISTENCE_ERROR` | 503 | the audit write raises. A success response is also withheld if the success write fails three times |
| `INTERNAL_ERROR` | 500 | an exception outside `GatewayError`, including a schema version that is not a positive integer string |

---

## Configuration

Settings load from the environment and from `.env` in the current directory (`config.py`). Unknown keys are ignored. Empty segments in a comma-separated `API_KEYS` value are dropped.

| Variable | Default | What the running process does with it |
| :--- | :--- | :--- |
| `APP_NAME` | `Structured Output Gateway` | Loaded. No caller reads it |
| `APP_ENV` | `development` | `production` refuses the published demo API keys and the published AES key. The `gateway` console script turns reload on only when this is `development`. `make dev` always passes `--reload` |
| `LOG_LEVEL` | `INFO` | Level for the JSON formatter installed at startup |
| `HOST` | `127.0.0.1` | Read only by the `gateway` console script. `make dev` binds `127.0.0.1` |
| `PORT` | `8000` | Read only by the `gateway` console script. `make dev` binds `8000` |
| `API_KEYS` | the two `sk-gateway-…` demo keys | Bearer allowlist. A comma-separated string is split and trimmed. A JSON array is not parsed as JSON. `APP_ENV=production` refuses the published demo keys |
| `IDEMPOTENCY_ENCRYPTION_KEY` | 64 hex characters, `0123456789abcdef` repeated | AES-GCM key for idempotency payloads. The default is public. `APP_ENV=production` refuses that default |
| `OPENAI_API_KEY` | `mock-openai-key` | Sent to OpenAI when the adapter is selected. Empty and the placeholders above select `DemoProvider` when `PROVIDER_MODE=auto`. `.env.example` sets this empty |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Prefix for the chat-completions call |
| `DEFAULT_MODEL_ALIAS` | `gpt-4o-mini` | Model name used when the request `model` is `default` or omitted |
| `PROVIDER_MODE` | `auto` | `auto` uses OpenAI only when the key is not a placeholder. `mock` always uses `DemoProvider`. `openai` always uses the OpenAI adapter |
| `DATABASE_URL` | `sqlite+aiosqlite:///./gateway.db` | Opened at startup unless a test has already replaced the repository. Tables are created if missing. Compose sets a Postgres URL. The image default is `sqlite+aiosqlite:////data/gateway.db` |
| `REQUEST_DEADLINE_SECONDS` | `60` | Passed into `RetryBudget.deadline_seconds` |
| `MAX_VALIDATION_REPAIRS` | `2` | Passed into the repair budget. Logical attempts still cap the loop at 3 |
| `MAX_PROVIDER_RETRIES` | `2` | Transient retries inside `ResilientProviderWrapper` on the OpenAI path |
| `MAX_TOTAL_PROVIDER_CALLS` | `5` | Orchestrator cap on calls it counts. Wrapper retries are outside this count |
| `MAX_PAYLOAD_BYTES` | `102400` | Enforced on the UTF-8 size of `input` |

`.env.example` also sets `LOG_LEVEL`, `HOST`, and `PORT`. The application does not read a `POSTGRES_PASSWORD` variable. Compose hard-codes the Postgres password in the database URL.

`alembic` is a direct dependency. There is no `alembic.ini` and no versions directory. Schema creation is `Base.metadata.create_all` inside `SQLAlchemyGenerationRepository.initialize`.

---

## What the process actually runs

These show up in `Implementation.md` or in older notes, and they are not what a request does today.

| You might expect | What the code does |
| :--- | :--- |
| The audit store is always in memory | `make dev` and Compose use SQLAlchemy. `demo.py` and the pytest fixtures use `InMemoryGenerationRepository` |
| `/health/ready` always says the database is connected | It pings a SQL repository and then says `connected`. An in-memory repository says `in_memory`. A failed ping is 503 |
| Alembic migrations | No migration project is checked in. Tables are created at startup |
| Provider 429 and timeouts are ignored | On the OpenAI path, `ResilientProviderWrapper` retries them. The demo provider does not use the wrapper. `metadata.provider_retries` stays `0` either way |
| A per-process rate limit | `RATE_LIMITED_BY_GATEWAY` is never raised |
| OpenTelemetry traces | Nothing in `src/` creates spans |
| `docker compose up` refuses the demo keys | Compose defaults `APP_ENV` to `development`, so the published demo keys are accepted. Setting `APP_ENV=production` without replacing `API_KEYS` and `IDEMPOTENCY_ENCRYPTION_KEY` makes the process exit |
| The prompt rewrites `<source_text>` inside the user text | The builder wraps the text. It does not escape tags inside it |
| `Implementation.md` is the current behavior | Its header still says implementation has not started, and it lists OpenTelemetry and Alembic. Use this README, `docs/architecture.md`, and `src/` |

The JSON log formatter drops a few extra field names (`raw_input`, `raw_output`, `authorization`, `api_key`, `prompt`). It does not scrub secrets out of the log message string.

---

## Project structure

```text
validated-JSON-agent/
├── demo.py                      # scripted demo (MockProvider, in-memory repo)
├── Makefile
├── pyproject.toml
├── uv.lock
├── .env.example                 # comma-separated API_KEYS; that form loads
├── Dockerfile                   # SQLite file under /data unless DATABASE_URL is set
├── docker-compose.yml           # gateway + Postgres 16
├── Implementation.md            # original design notes; header says work has not started
├── .github/workflows/ci.yml     # ruff, mypy, pytest, pip-audit, secret scan
├── src/structured_output_gateway/
│   ├── __init__.py              # __version__ == "1.0.0"
│   ├── main.py                  # FastAPI app, request id, lifespan DB, /metrics mount
│   ├── config.py                # AppSettings
│   ├── py.typed
│   ├── api/
│   │   ├── dependencies.py      # settings, registry, provider build, auth
│   │   ├── errors.py            # public error envelope
│   │   └── routes/
│   │       ├── generations.py
│   │       ├── health.py
│   │       └── schemas.py
│   ├── application/
│   │   ├── orchestrator.py      # parse → schema → business → repair loop
│   │   ├── parser.py
│   │   └── prompt_builder.py
│   ├── domain/
│   │   ├── failures.py
│   │   ├── policies.py          # RetryBudget, no-progress hash, RetryPolicy
│   │   ├── registry.py
│   │   ├── schema_projection.py
│   │   ├── types.py
│   │   ├── schemas/
│   │   │   ├── customer_profile_v1.py
│   │   │   ├── invoice_extraction_v1.py
│   │   │   └── support_ticket_v1.py
│   │   └── validators/
│   │       ├── customer_profile_v1.py
│   │       ├── invoice_extraction_v1.py
│   │       └── support_ticket_v1.py
│   ├── infrastructure/
│   │   ├── observability/
│   │   │   ├── logging.py       # JSON formatter
│   │   │   └── metrics.py       # structured_generation_* collectors
│   │   ├── persistence/
│   │   │   ├── encryption.py
│   │   │   ├── models.py
│   │   │   └── repository.py    # in-memory and SQLAlchemy
│   │   └── providers/
│   │       ├── demo_provider.py # offline regex provider used by the HTTP app
│   │       ├── mock_provider.py # scripted provider used by demo.py and tests
│   │       ├── openai_adapter.py
│   │       └── resilience.py    # transient retries around the OpenAI adapter
│   └── ports/
│       ├── clock.py
│       ├── provider.py
│       ├── repository.py
│       └── telemetry.py
├── tests/
│   ├── conftest.py
│   ├── integration/
│   │   ├── test_api_routes.py
│   │   ├── test_orchestrator.py
│   │   └── test_sql_repository.py
│   └── unit/
│       ├── test_config.py
│       ├── test_encryption.py
│       ├── test_parser.py
│       ├── test_policies.py
│       ├── test_prompt_builder.py
│       ├── test_registry.py
│       ├── test_resilience.py
│       ├── test_schema_projection.py
│       ├── test_schemas.py
│       └── test_validators.py
└── docs/
    ├── architecture.md
    └── decisions/               # ADR-001 through ADR-015
```

There is no `tests/fixtures/` directory and no `docs/PLAN.md` in this tree.

---

## Tests

The suite does not call OpenAI and does not need Redis, Postgres, or an API key. SQL repository tests use SQLite. On this tree, `pytest` reported 66 passed. `make test` runs `pytest` with coverage. The coverage number is printed. Nothing fails the run because coverage is under a threshold. CI runs `ruff check`, `ruff format --check`, `mypy` (targets come from `pyproject.toml`: `src` and `tests`), and plain `pytest`, then `pip-audit` and a secret scan.

```bash
. .venv/bin/activate
pytest
ruff check src tests
ruff format --check src tests
mypy src tests
```

| File | What it locks in |
| :--- | :--- |
| `tests/unit/test_parser.py` | one object, fence stripping, empty input, bad syntax, array root, `NaN` / `Infinity`, and a pre-parsed dict returned as-is |
| `tests/unit/test_schemas.py` | field bounds for the three models |
| `tests/unit/test_validators.py` | invoice arithmetic and the security-ticket priority rule |
| `tests/unit/test_policies.py` | repair budget and the repeated-signature stop |
| `tests/unit/test_registry.py` | the three v1 schemas, a missing schema, a disabled schema |
| `tests/unit/test_prompt_builder.py` | `<source_text>` wrapping and repair feedback |
| `tests/unit/test_encryption.py` | AES-GCM round trip and key length |
| `tests/unit/test_config.py` | comma-separated `API_KEYS`, production refusal of published secrets, `PROVIDER_MODE` |
| `tests/unit/test_resilience.py` | one transient failure is retried |
| `tests/unit/test_schema_projection.py` | provider schemas drop keywords OpenAI strict mode rejects |
| `tests/integration/test_orchestrator.py` | first-try success, JSON repair, invoice repair, no-progress stop, and the configured deadline |
| `tests/integration/test_api_routes.py` | health, schema list, generation, idempotency replay, and the demo-provider invoice |
| `tests/integration/test_sql_repository.py` | a SQL lifecycle and idempotency expiry |

---

## Troubleshooting

| What you see | What is going on | What to do |
| :--- | :--- | :--- |
| `cd: validated-JSON-Agent: No such file or directory` | The clone directory is `validated-JSON-agent` | `cd validated-JSON-agent` |
| `make install` fails because `.venv` already exists | The recipe runs `uv venv` without replacing an existing directory | `. .venv/bin/activate` and keep going, or remove `.venv` and run `make install` again |
| `APP_ENV=production` and startup names the published demo keys or the published AES key | Production refuses the values shipped in source and `.env.example` | For local work leave `APP_ENV=development`. For a real deployment set `API_KEYS` and `IDEMPOTENCY_ENCRYPTION_KEY` to values that are not the published ones |
| The allowlist is not the keys you typed | `API_KEYS` is split on commas. A JSON array is not parsed | Use `key-a,key-b` with no brackets |
| `sh: source: not found` | `/bin/sh` has no `source` | `. .venv/bin/activate` |
| `POST /v1/generations` returns 422 `VALIDATION_RETRY_EXHAUSTED` with no API key | The demo provider's regex did not find the fields, so the pipeline rejected `{}` | Use the invoice sentence in [Run without a paid key](#run-without-a-paid-key), or `make demo` for the scripted repair |
| `POST /v1/generations` returns 502 `PROVIDER_AUTH_ERROR` | `PROVIDER_MODE` selected OpenAI and the key was rejected | Leave the key empty for the demo provider, or set a real key |
| `make dev` does not listen, or the port is busy | The recipe always binds `127.0.0.1:8000` | Stop the other process on 8000, or run uvicorn yourself on another port |
| `/health/ready` is 503 `Audit database unreachable` | The SQL repository could not be pinged | Check `DATABASE_URL`. The default file is `./gateway.db` in the working directory |
| Changing `MAX_VALIDATION_REPAIRS` above 2 changes nothing | Logical attempts are hard-capped at 3 | Lower the setting to tighten the loop. The extra repairs are not reachable |
| `/metrics` is a redirect | The mount is `/metrics` and Prometheus serves `/metrics/` | Follow the redirect. The body includes `python_*` and `structured_generation_*` |
| `docker compose up` cannot bind port 5432 | Compose publishes Postgres on port 5432 | Stop the other Postgres, or change the host port |
| `docker compose up` with `APP_ENV=production` restarts the gateway | The published demo secrets are still in the environment | Leave `APP_ENV=development` for a local stack, or replace both secrets |

---

## Docker

```bash
docker compose up --build -d
curl -sS http://127.0.0.1:8000/health/ready
```

Compose runs the gateway with PostgreSQL 16 and publishes host ports `8000` and `5432` on all interfaces. `DATABASE_URL` points at that database, and the gateway uses it. `APP_ENV` defaults to `development`, `OPENAI_API_KEY` defaults to empty (demo provider), and the demo bearer keys are the published ones. Stop any local Postgres on `5432` first.

The image without Compose uses SQLite at `/data/gateway.db` and listens on `0.0.0.0:8000`.

---

## Read next

* [docs/architecture.md](docs/architecture.md) — trust layers and the metadata-only audit. Where it disagrees with this README, follow the code under `src/`.
* [docs/decisions/](docs/decisions/) — ADRs for the choices behind the code. The code wins where an ADR describes a path this tree does not take.

| ADR | Decision |
| :--- | :--- |
| [ADR-001](docs/decisions/ADR-001-service-scope.md) | Predefined versioned schemas, not caller-supplied schemas |
| [ADR-002](docs/decisions/ADR-002-source-of-schema-truth.md) | Pydantic is the source of the schema |
| [ADR-003](docs/decisions/ADR-003-provider-constraint-and-final-trust.md) | Provider JSON mode does not replace our checks |
| [ADR-004](docs/decisions/ADR-004-retry-domains-separation.md) | Provider retries and validation repairs are different budgets |
| [ADR-005](docs/decisions/ADR-005-provider-abstraction-strategy.md) | A narrow provider port |
| [ADR-006](docs/decisions/ADR-006-persistence-privacy-metadata-only.md) | Persist metadata, not raw prompts |
| [ADR-007](docs/decisions/ADR-007-fail-closed-audit-persistence.md) | Write the audit row before spending a provider call |
| [ADR-008](docs/decisions/ADR-008-idempotency-payload-encryption.md) | Encrypt cached responses with AES-GCM |
| [ADR-009](docs/decisions/ADR-009-immutable-schema-versioning.md) | Schema versions are immutable |
| [ADR-010](docs/decisions/ADR-010-strict-parser-semantics.md) | One JSON object, no prose scraping |
| [ADR-011](docs/decisions/ADR-011-readiness-probe-isolation.md) | Readiness does not call the model provider |
| [ADR-012](docs/decisions/ADR-012-no-automatic-cross-provider-fallback.md) | No silent failover to a second provider |
| [ADR-013](docs/decisions/ADR-013-mechanical-business-validators.md) | Business rules are mechanical, not another model call |
| [ADR-014](docs/decisions/ADR-014-startup-provider-schema-projection.md) | Build the provider schema when the registry is created |
| [ADR-015](docs/decisions/ADR-015-bearer-api-key-authentication.md) | Static bearer allowlist |

* [Implementation.md](Implementation.md) — the original design spec. It may be out of date. The header still says implementation has not started.

`docs/PLAN.md` is not in this tree.

---

## Makefile

| Target | What it runs |
| :--- | :--- |
| `make install` | `uv venv .venv --python 3.12`, then `uv pip install -e ".[dev]"`. Fails if `.venv` already exists |
| `make dev` | uvicorn with reload on `127.0.0.1:8000` |
| `make test` | `pytest --cov=structured_output_gateway tests/` |
| `make lint` | `ruff check src tests` |
| `make format` | `ruff format src tests` |
| `make typecheck` | `mypy src tests` |
| `make demo` | `python demo.py` |
| `make docker-up` | `docker compose up --build -d` |
| `make clean` | caches and build output |

The installed console script `gateway` calls `structured_output_gateway.main:run`, which does read `HOST`, `PORT`, and `APP_ENV`.

---

## License

[MIT](LICENSE). Copyright Pranjulya Bajpai.
