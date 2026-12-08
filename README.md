# Structured Output Gateway

A FastAPI service that returns model JSON only after a strict parse, a JSON Schema check, and a business-rule check have all passed.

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

* **Parse untrusted model text** into exactly one JSON object. Empty output, `NaN`, and a non-object root are rejected. One surrounding markdown fence is stripped first (`src/structured_output_gateway/application/parser.py`).
* **Use a Pydantic model as the contract**, then publish that model as JSON Schema for callers and for OpenAI `response_format` (`domain/schemas/`, `domain/schema_projection.py`).
* **Write business rules a schema cannot express.** Invoice money is checked with `Decimal` (line total, subtotal, and total, with a `0.01` tolerance). A `security` support ticket must be `high` or `urgent` (`domain/validators/`).
* **Repair inside a budget, then stop.** A failed check is sent back to the model as issue codes. The loop stops after two repairs, when the same failure signature repeats, or when the in-code budget runs out (`application/orchestrator.py`, `domain/policies.py`).
* **Put an HTTP edge in front of that loop:** a bearer allowlist, a 100 KiB input cap (and a raw-body cap 4096 bytes above that), request ids, and an optional idempotency replay (`api/routes/generations.py`).
* **Tell a file that exists from a path the process actually calls.** Postgres, Alembic, and the provider-retry wrapper are in the tree and are not wired. The Prometheus counters are registered and move when a generation runs. See [What the process actually runs](#what-the-process-actually-runs).

---

## The problem

A model often returns something that looks like JSON and is still wrong: a missing field, a string where a number belongs, or an invoice whose line items do not add up to the total. Calling code that does `json.loads` and hopes will store that object.

This gateway sits between the caller and the model.

1. It asks the provider for JSON that matches a registered schema (`customer_profile`, `invoice_extraction`, or `support_ticket`, each at version `1`).
2. It parses the text itself.
3. It validates the object with the Pydantic model.
4. It runs the business validator for that schema.
5. It returns the canonical object from `model_dump(mode="json")` only when every step passed. The audit row for that request is an in-memory record, written before the provider call and updated after success.

Three schemas ship in the registry. You do not post your own JSON Schema.

---

## Quick start

You need `git`, `make`, and [uv](https://github.com/astral-sh/uv) 0.13 or newer. `make install` creates `.venv` when it is missing and installs the package into it. The Makefile asks uv for any CPython that satisfies `requires-python` (`>=3.12`). uv downloads an interpreter if one is not already installed. A second `make install` reuses the existing `.venv` and does not wipe the packages already in it.

```bash
git clone https://github.com/pranjulya/validated-JSON-agent.git
cd validated-JSON-agent
make install
cp .env.example .env
make test
make demo
```

The directory name is `validated-JSON-agent`. The clone URL uses that spelling. `cd validated-JSON-Agent` fails on a case-sensitive filesystem.

`cp .env.example .env` is enough. The example file's `API_KEYS` line is comma-separated, and that form loads. A JSON array also loads: `API_KEYS='["k1","k2"]'` becomes `['k1', 'k2']`. `make test` and `make demo` pass with that `.env` and also when no `.env` file exists. Copy the example when you want the server to use the keys in it.

Activate the venv in this shell with `. .venv/bin/activate`. `/bin/sh` has no `source` command.

### Start the server

```bash
make dev
```

`make dev` runs uvicorn with reload on `http://127.0.0.1:8000`. It does not read `HOST` or `PORT`. With no `.env`, `APP_ENV` stays `development`, the allowlist is the two default keys in `config.py`, and `OPENAI_API_KEY` is the placeholder `mock-openai-key`.

```bash
curl http://127.0.0.1:8000/health/live
# {"status":"alive","version":"1.0.0"}

curl http://127.0.0.1:8000/health/ready
# {"status":"ready","version":"1.0.0","schemas_loaded":3,"database":"in_memory"}

curl http://127.0.0.1:8000/v1/schemas \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

`/health/ready` is unauthenticated. `"database": "in_memory"` is the name reported by the repository the process actually uses (`InMemoryGenerationRepository`). The handler does not open `DATABASE_URL`. See [What the process actually runs](#what-the-process-actually-runs).

Interactive docs (no auth) are at <http://127.0.0.1:8000/docs> and <http://127.0.0.1:8000/redoc>.

---

## Run without a paid key

`make demo` and `python demo.py` need no API key. They call `StructuredGenerationService` with `MockProvider` and print four scripted scenarios, then exit. There is no prompt to type into.

| Scenario | What it shows |
| :--- | :--- |
| 1 | `customer_profile:1` accepts a well-formed object on the first attempt |
| 2 | An invoice whose `total` is `999.00` fails `INVOICE_TOTAL_MISMATCH`, a second scripted response corrects it to `385.00`, and the service returns `repaired: true` |
| 3 | The prompt builder wraps the user text in `<source_text>` tags. A `<source_text>` or `<prior_output>` tag inside that text is rewritten with square brackets, so it cannot close the envelope. The mock returns a normal profile. That does not prove a live model will ignore other instructions inside the text |
| 4 | The registry lists `customer_profile`, `invoice_extraction`, and `support_ticket`, each at version `1` |

`make test` is the same idea: every test uses the in-memory repository and `MockProvider`. It does not call OpenAI.

**`POST /v1/generations` on the HTTP server calls OpenAI.** There is no offline provider switch. With the default key, or with `OPENAI_API_KEY=your-openai-api-key-here` from `.env.example`, a real request returns:

```json
{
  "error": {
    "code": "PROVIDER_AUTH_ERROR",
    "message": "Provider authentication failure.",
    "request_id": "req_readme_live",
    "retryable": false,
    "details": []
  }
}
```

HTTP 502. The `request_id` is the `X-Request-ID` you sent, or `req_` plus 16 hex characters when you omit that header.

Health, schema discovery, and `/metrics/` do not call the provider. A generation that passes validation needs a real `OPENAI_API_KEY` from <https://platform.openai.com/api-keys>. OpenAI bills each upstream completion. The running loop stops after three logical attempts (the first call plus up to two repairs), so one HTTP request can be three billed completions. Set a project budget on that key. The model alias sent upstream is `gpt-4o-mini` unless the JSON body sets `model` to something else.

An offline provider for this HTTP route is not in this service. The proposed work is written up in [docs/PLAN.md](docs/PLAN.md).

---

## How validation works

```text
client JSON  { schema_name, schema_version, input }
        |
        v
raw body <= MAX_PAYLOAD_BYTES + 4096
bearer allowlist, non-empty input, UTF-8 size of input <= MAX_PAYLOAD_BYTES
        |
        v
in-memory RECEIVED row (SHA-256 of the input, not the input text)
        |
        v
PromptBuilder
  system rules + user text inside <source_text> ... </source_text>
        |
        v
provider.generate
  HTTP server: OpenAI POST {OPENAI_BASE_URL}/chat/completions
               response_format type json_schema
  demo.py and tests: MockProvider (scripted text, no network)
        |
        v
1. Parse          one JSON object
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
  in-memory success row
  HTTP 200
```

The repair budget is the `RetryBudget` dataclass defaults. The loop constructs `RetryBudget()` and does not read `REQUEST_DEADLINE_SECONDS` or the `MAX_*` repair keys from the environment.

| Stop condition | Default in code |
| :--- | :--- |
| Validation repairs already used | 2 (`max_validation_repairs`) |
| Logical attempts already used | 3 (`max_logical_attempts`) |
| Provider calls already used | 5 (`max_total_provider_calls`) |
| Wall clock since the budget was created | 60 seconds (`deadline_seconds`) |
| Same failure signature as the previous attempt | SHA-256 of the canonical JSON (or the raw text) plus the sorted issue codes |

A provider error (auth, HTTP 429, timeout, 5xx, refusal) is recorded and the loop stops. `provider_retries` in the success metadata stays `0` because that path does not retry. `ResilientProviderWrapper` implements backoff and is never constructed.

The parser:

* when the provider supplies `parsed_json`, serializes it with `allow_nan=False` and runs that string through the same checks. A non-finite number or a value that cannot be serialized is `JSON_PARSE_ERROR`
* rejects empty or whitespace-only text (`EMPTY_OUTPUT`)
* if the text starts with a markdown fence, removes that opening fence (an optional `json` tag included) and removes a closing fence when it is the end of the text
* rejects `NaN`, `Infinity`, `-Infinity`, and a number that overflows to a non-finite float (for example `1e309`)
* rejects a repeated name inside one object, at any depth (`DUPLICATE_KEY`). The same name in two different objects is allowed
* rejects nesting deeper than 64 (`NESTING_TOO_DEEP`) and provider text larger than 1 MiB (`OUTPUT_TOO_LARGE`) before `json.loads`
* requires the root to be an object (`INVALID_ROOT_TYPE` for an array or a scalar)
* surfaces other `json.loads` failures as `MALFORMED_JSON_SYNTAX`

A `finish_reason` of `length`, in any letter case, is a repairable parse failure (`TRUNCATED_OUTPUT`) even when the text is valid JSON. The same repair budget applies. After the budget stops, the HTTP code is still `VALIDATION_RETRY_EXHAUSTED`.

Pydantic models use `extra="forbid"`. `age` is a `StrictInt` or null, so a boolean, a float, or a numeric string is a schema error. An email is accepted only when the submitted text is already the normalized bare address, so `EmailStr` does not rewrite it. An invoice date must be a real `YYYY-MM-DD`. Currency must already match `^[A-Z]{3}$`. Money fields are decimal strings of at most 20 significant digits, with no leading zero (`0` and `0.00` are allowed). A customer name still has surrounding whitespace stripped.

Business checks that run after the model accepts the object:

| Schema | Issue code | Rule |
| :--- | :--- | :--- |
| `customer_profile:1` | `CUSTOMER_NAME_EMPTY` | name still empty after trim |
| `invoice_extraction:1` | `INVOICE_LINE_TOTAL_MISMATCH` | `line_total` differs from `quantity * unit_price` by more than `0.01` (`ROUND_HALF_UP` to cents) |
| `invoice_extraction:1` | `INVOICE_SUBTOTAL_MISMATCH` | `subtotal` differs from the sum of line totals by more than `0.01` |
| `invoice_extraction:1` | `INVOICE_TOTAL_MISMATCH` | `total` differs from `subtotal + tax` by more than `0.01` |
| `invoice_extraction:1` | `INVOICE_AMOUNT_OUT_OF_RANGE` | a product or a running sum does not fit in 28 decimal digits. Later checks on that invoice are skipped |
| `support_ticket:1` | `SECURITY_TICKET_PRIORITY_TOO_LOW` | `category` is `security` and `priority` is not `high` or `urgent` |

When the repair budget stops on a validation failure, the HTTP code is `VALIDATION_RETRY_EXHAUSTED` (422). The `details` array carries the last issue codes. Parse and schema failures are not returned as their own top-level codes after the loop finishes.

---

## API

`/v1/*` requires `Authorization: Bearer <key>`. The key must be in `API_KEYS`. With no `.env`, and with `APP_ENV` left at `development`, the allowlist is `sk-gateway-demo-key-12345` and `sk-gateway-prod-key-67890`. Those strings are the defaults in source. They are fine on localhost. Do not expose this port. `APP_ENV=production` refuses to start while either published demo key, or the published AES key, is still configured. Each full API key has its own idempotency cache. `client_id` is the HMAC-SHA256 of the entire token, keyed by `IDEMPOTENCY_ENCRYPTION_KEY`, written as 64 hex characters. The two default keys do not share a cache.

| Method and path | Auth | Calls OpenAI | What you get |
| :--- | :---: | :---: | :--- |
| `GET /health/live` | no | no | `{"status":"alive","version":"1.0.0"}` |
| `GET /health/ready` | no | no | schemas loaded, plus `"database":"in_memory"` |
| `GET /v1/schemas` | bearer | no | the three callable schemas |
| `GET /v1/schemas/{name}/versions/{version}` | bearer | no | title, lifecycle, JSON Schema, examples |
| `POST /v1/generations` | bearer | yes | validated object, or an error envelope |
| `GET /metrics` | no | no | 307 to `/metrics/` |
| `GET /metrics/` | no | no | default Python process collectors, plus the `structured_generation_*` series |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | no | no | generated API docs |

Every response from the application includes `X-Request-ID`. A raw body larger than `MAX_PAYLOAD_BYTES` + 4096 bytes is rejected by the framework before that middleware, as plain text `Content Too Large` (HTTP 413) with no `X-Request-ID` and no JSON envelope. An `input` of 102401 `x` characters still fits under that raw cap and returns the JSON `PAYLOAD_TOO_LARGE` envelope.

### List schemas

```bash
curl -sS http://127.0.0.1:8000/v1/schemas \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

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

Missing header:

```json
{
  "error": {
    "code": "AUTHENTICATION_FAILED",
    "message": "Missing Authorization header.",
    "request_id": "req_36ac67913269475d",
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

The body includes `schema_name`, `schema_version`, `title` (`Customer Profile Extraction`), `description`, `lifecycle` (`active`), `max_output_tokens` (`1000`), `json_schema` (the Pydantic JSON Schema), and `examples`. The registered example output is:

```json
{ "name": "John Smith", "email": "john@example.com", "age": 35 }
```

`invoice_extraction` version `1` allows up to 3000 output tokens. `support_ticket` version `1` allows 1500. Version `9` of a known name returns 404 `SCHEMA_NOT_FOUND`.

### Generate

Request fields:

| Field | Required | Meaning |
| :--- | :---: | :--- |
| `schema_name` | yes | `customer_profile`, `invoice_extraction`, or `support_ticket` |
| `schema_version` | yes | `"1"` |
| `input` | yes | source text. Blank text is 422. UTF-8 length over `MAX_PAYLOAD_BYTES` is 413 |
| `provider` | no | default `"default"`. Stored on the audit row. The process has one provider, the OpenAI adapter |
| `model` | no | default `"default"`, which the adapter sends as `DEFAULT_MODEL_ALIAS` (`gpt-4o-mini`). Any other string is sent as the OpenAI model name |

This curl is what `make dev` returns when `OPENAI_API_KEY` is missing or is the example placeholder. It was run against the server:

```bash
curl -sS -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer sk-gateway-demo-key-12345" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req_readme_live" \
  -d '{"schema_name":"customer_profile","schema_version":"1","input":"Jane jane@x.io"}'
```

```json
{
  "error": {
    "code": "PROVIDER_AUTH_ERROR",
    "message": "Provider authentication failure.",
    "request_id": "req_readme_live",
    "retryable": false,
    "details": []
  }
}
```

When the provider returns an object that passes all three checks, the same route returns 200. The tests produce that body by swapping in `MockProvider`. `make dev` does not. This is the success body for the customer-profile case, with the request id supplied by the client:

```json
{
  "request_id": "req_readme_demo",
  "schema_name": "customer_profile",
  "schema_version": "1",
  "status": "success",
  "data": {
    "name": "Bruce Wayne",
    "email": "bruce@wayne.com",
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

The invoice repair in `make demo` produces this `data` object. Driving the HTTP route with a mock that first returns `total: "999.00"` and then `total: "385.00"` returns:

```json
{
  "request_id": "req_demo_002",
  "schema_name": "invoice_extraction",
  "schema_version": "1",
  "status": "success",
  "data": {
    "invoice_number": "INV-2026-99",
    "invoice_date": "2026-08-20",
    "currency": "USD",
    "line_items": [
      {
        "description": "Consulting",
        "quantity": "2",
        "unit_price": "150.00",
        "line_total": "300.00"
      },
      {
        "description": "Setup Fee",
        "quantity": "1",
        "unit_price": "50.00",
        "line_total": "50.00"
      }
    ],
    "subtotal": "350.00",
    "tax": "35.00",
    "total": "385.00"
  },
  "metadata": {
    "logical_attempts": 2,
    "provider_calls": 2,
    "validation_retries": 1,
    "provider_retries": 0,
    "repaired": true
  }
}
```

Token counts are not in this JSON. They stay on the internal usage object.

If the model keeps returning the bad total, the route returns 422:

```json
{
  "error": {
    "code": "VALIDATION_RETRY_EXHAUSTED",
    "message": "The service could not produce trusted output matching the requested schema and business rules.",
    "request_id": "req_099ccd49f63948fb",
    "retryable": false,
    "details": [
      {
        "code": "INVOICE_TOTAL_MISMATCH",
        "path": "total",
        "message": "Declared total (999.00) does not match subtotal (200.00) + tax (45.90) = 245.90."
      }
    ]
  }
}
```

Other bodies checked against the running app:

| Request | HTTP | Code |
| :--- | :---: | :--- |
| `input` of 102401 `x` characters | 413 | `PAYLOAD_TOO_LARGE` (`Input payload (102401 bytes) exceeds maximum limit of 102400 bytes.`) |
| raw body larger than 106496 bytes (100 KiB plus 4096) | 413 | plain text `Content Too Large`, before auth. No JSON envelope and no `X-Request-ID` |
| `input` is whitespace | 422 | `REQUEST_VALIDATION_ERROR` (`Input text cannot be empty or whitespace.`) |
| body omits `schema_version` and `input` | 422 | `REQUEST_VALIDATION_ERROR`, details `REQUEST_FIELD_INVALID` at `body.schema_version` and `body.input` |
| `schema_name` `nope` | 404 | `SCHEMA_NOT_FOUND` |

`support_ticket:1` fields are `title` (5–200 characters), `category` (`billing`, `technical`, `account`, `security`, `other`), `priority` (`low`, `medium`, `high`, `urgent`), and `description` (10–4000 characters).

### Idempotency

Send `Idempotency-Key` when a client retry must not call the model twice.

* Same key and the same JSON body: 200, header `X-Idempotent-Replay: true`, and the stored body. The provider is not called again.
* Same key and a different body: 409 `IDEMPOTENCY_CONFLICT` (`Idempotency key was reused with a different request payload.`).
* The stored body is AES-GCM ciphertext in the in-memory repository. Associated data is the `client_id`, the idempotency-key hash, and the request hash. A tag mismatch returns 500 `INTERNAL_ERROR` (`Cached idempotency payload could not be verified.`) and does not call the provider. The key is `IDEMPOTENCY_ENCRYPTION_KEY`, a 64-character hex string (32 bytes). The default in source and in `.env.example` is public. `APP_ENV=production` refuses that default. A process restart drops the cache. Records carry a 24-hour expiry, and a read past `expires_at` misses.

`X-Correlation-ID` is copied onto the outbound provider request. It is not a field in the JSON response.

### Failure codes you can hit

`domain/failures.py` defines more codes than the running loop raises. `RATE_LIMITED_BY_GATEWAY` is never raised. `PROVIDER_RETRY_EXHAUSTED` is not produced, because provider failures are not retried.

| Code | HTTP | When the running process returns it |
| :--- | :---: | :--- |
| `AUTHENTICATION_FAILED` | 401 | missing header, bad scheme, or unknown key |
| `PAYLOAD_TOO_LARGE` | 413 | input larger than `max_payload_bytes` |
| `REQUEST_VALIDATION_ERROR` | 422 | FastAPI rejects the body, or `input` is blank |
| `SCHEMA_NOT_FOUND` | 404 | name or version is not registered |
| `SCHEMA_VERSION_DISABLED` | 409 | a registered version whose lifecycle is `disabled`. The three shipped versions are `active` |
| `IDEMPOTENCY_CONFLICT` | 409 | idempotency key reused with a different body |
| `PROVIDER_AUTH_ERROR` | 502 | provider returns 401 or 403 |
| `PROVIDER_BAD_REQUEST` | 502 | provider returns some other non-200 |
| `PROVIDER_RATE_LIMIT` | 503 | provider returns 429. The loop stops |
| `PROVIDER_UNAVAILABLE` | 503 | provider returns 500, 502, 503, or 504, or the connection fails. The loop stops |
| `PROVIDER_TIMEOUT` | 504 | the HTTP client times out. The loop stops |
| `PROVIDER_REFUSAL` | 422 | the provider message has `refusal` set |
| `VALIDATION_RETRY_EXHAUSTED` | 422 | parse, schema, or business checks still fail when the repair budget stops |
| `DEADLINE_EXCEEDED` | 504 | the 60-second `RetryBudget` clock runs out |
| `PERSISTENCE_ERROR` | 503 | the audit write raises. A success response is also withheld if the success write fails three times |
| `INTERNAL_ERROR` | 500 | an exception outside `GatewayError` |

---

## Configuration

Settings load from the environment and from `.env` in the current directory (`config.py`). Unknown keys are ignored.

| Variable | Default | What the running process does with it |
| :--- | :--- | :--- |
| `APP_NAME` | `Structured Output Gateway` | Loaded. No caller reads it |
| `APP_ENV` | `development` | `production` refuses the published demo API keys and the published AES key. The `gateway` console script turns reload on only when this is `development`. `make dev` always passes `--reload` |
| `LOG_LEVEL` | `INFO` | Level for the JSON formatter installed at startup |
| `HOST` | `127.0.0.1` | Read only by the `gateway` console script. `make dev` binds `127.0.0.1` |
| `PORT` | `8000` | Read only by the `gateway` console script. `make dev` binds `8000` |
| `API_KEYS` | the two `sk-gateway-…` demo keys | Bearer allowlist. A comma-separated string or a JSON array of strings both load. A value that starts with `[` is parsed as JSON. Blank entries are rejected. `APP_ENV=production` refuses the published demo keys |
| `IDEMPOTENCY_ENCRYPTION_KEY` | 64 hex characters, `0123456789abcdef` repeated | AES-GCM key for idempotency payloads. The default is public. `APP_ENV=production` refuses that default |
| `OPENAI_API_KEY` | `mock-openai-key` | Bearer token on the upstream chat-completions call. A real call needs a real key |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Prefix for `POST /chat/completions`. Any string is accepted |
| `DEFAULT_MODEL_ALIAS` | `gpt-4o-mini` | Model name used when the request `model` is `default` or omitted |
| `DATABASE_URL` | `sqlite+aiosqlite:///:memory:` | Loaded. Never read. The repository is always `InMemoryGenerationRepository` |
| `REQUEST_DEADLINE_SECONDS` | `60` | Loaded onto settings. The repair loop uses `RetryBudget.deadline_seconds`, which stays `60` |
| `MAX_PAYLOAD_BYTES` | `102400` | Enforced on the UTF-8 size of `input` |

`.env.example` also sets `MAX_VALIDATION_REPAIRS`, `MAX_PROVIDER_RETRIES`, and `MAX_TOTAL_PROVIDER_CALLS`. Those names are not fields. `extra="ignore"` drops them. The numbers that actually bound a request are the `RetryBudget` defaults in the table in [How validation works](#how-validation-works). `.env.example` sets `POSTGRES_PASSWORD` for Docker Compose only. The application does not read it.

`alembic` is a dependency. There is no `alembic.ini` and no versions directory. `SQLAlchemyGenerationRepository` exists and `get_repository()` never constructs it.

---

## What the process actually runs

These show up in older docs, in `docker-compose.yml`, or as modules, and they are not what a request does today.

| You might expect | What the code does |
| :--- | :--- |
| Postgres, pointed at by `DATABASE_URL` and by Compose | Audit and idempotency rows live in process memory. A restart clears them |
| `/health/ready` proves the database | The handler checks that the registry is non-empty, then returns `"database": "in_memory"` from the repository. It does not open a connection |
| Alembic migrations | The package depends on Alembic. No migration project is checked in |
| `REQUEST_DEADLINE_SECONDS` and the `MAX_*` repair keys change the loop | Only `MAX_PAYLOAD_BYTES` is enforced, and the raw-body cap is that value plus 4096. The loop uses `RetryBudget()` defaults |
| Provider 429 and timeouts are retried with jitter | The orchestrator records the attempt and stops. `ResilientProviderWrapper` is unused |
| A per-process rate limit | `RATE_LIMITED_BY_GATEWAY` is never raised |
| OpenTelemetry traces | Nothing in `src/` creates spans. `opentelemetry-api` is present because FastAPI depends on it |
| `docker compose up` is a working stack | Compose sets `APP_ENV=production` and injects the published demo `API_KEYS` and AES key. Settings refuse those values, so the gateway process exits and Compose restarts it. The app would still ignore `DATABASE_URL`. Published ports bind to `127.0.0.1`. Use `make dev` |
| An offline provider on `POST /v1/generations` | Not implemented. `MockProvider` is for `demo.py` and tests. See [docs/PLAN.md](docs/PLAN.md) |

Prometheus is wired. `create_app` constructs `PrometheusTelemetry`, which registers the `structured_generation_*` collectors, and a generation increments them. `GET /metrics` is a 307 to `/metrics/`. An idempotent replay returns before the orchestrator, so it does not increment those series.

The original design spec is [docs/design/original-implementation-spec.md](docs/design/original-implementation-spec.md). A note at the top says it may be out of date, and the old header still says implementation has not started. Behavior for this tree is this README, [docs/architecture.md](docs/architecture.md), and the files under `src/`. Where `docs/architecture.md` describes provider retries, treat the table above as the code.

---

## Project structure

```text
validated-JSON-agent/
├── demo.py                      # offline scripted demo (MockProvider)
├── Makefile
├── pyproject.toml
├── .env.example                 # comma-separated API_KEYS; that form loads
├── Dockerfile
├── docker-compose.yml           # Postgres + gateway; app does not use the database
├── .github/workflows/ci.yml     # ruff, mypy, pytest, import with .env.example
├── src/structured_output_gateway/
│   ├── __init__.py              # __version__ == "1.0.0"
│   ├── main.py                  # FastAPI app, request id, /metrics mount
│   ├── config.py                # AppSettings
│   ├── py.typed
│   ├── api/
│   │   ├── dependencies.py      # settings, registry, in-memory repo, OpenAI adapter, auth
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
│   │   │   ├── logging.py       # JSON formatter; secret-shaped text is scrubbed. Routes do not emit audit lines
│   │   │   └── metrics.py       # structured_generation_* collectors, registered at startup
│   │   ├── persistence/
│   │   │   ├── encryption.py
│   │   │   ├── models.py        # SQLAlchemy models, unused by the app factory
│   │   │   └── repository.py    # InMemoryGenerationRepository is what runs
│   │   └── providers/
│   │       ├── mock_provider.py
│   │       ├── openai_adapter.py
│   │       └── resilience.py    # unused wrapper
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
│   │   └── test_request_body_limit.py
│   └── unit/
│       ├── test_api_key_auth.py
│       ├── test_config.py
│       ├── test_encryption.py
│       ├── test_logging.py
│       ├── test_parser.py
│       ├── test_policies.py
│       ├── test_prompt_builder.py
│       ├── test_registry.py
│       ├── test_schemas.py
│       └── test_validators.py
└── docs/
    ├── architecture.md
    ├── PLAN.md                  # follow-up features; not implemented
    ├── design/
    │   └── original-implementation-spec.md
    └── decisions/               # ADR-001 through ADR-015
```

There is no `tests/fixtures/` directory.

---

## Tests

The suite does not call OpenAI and does not need Redis, Postgres, or an API key. `make test` reported `113 passed` and `87%` line coverage (`1546` statements, `196` missed). The coverage number is printed. Nothing fails the run because coverage is under a threshold. CI runs `ruff check`, `ruff format --check`, `mypy src tests`, and plain `pytest`, then copies `.env.example` to `.env` and imports the app.

```bash
. .venv/bin/activate
pytest
ruff check src tests
ruff format --check src tests
mypy src tests
```

`make test` is `pytest --cov=structured_output_gateway tests/`. `make lint` and `make typecheck` match the ruff and mypy commands.

| File | What it locks in |
| :--- | :--- |
| `tests/unit/test_parser.py` | one object, fence stripping, empty input, bad syntax, array root, `NaN` / `Infinity`, overflow, duplicate keys, deep nesting |
| `tests/unit/test_schemas.py` | field bounds, email, currency, extra fields forbidden, no type coercion |
| `tests/unit/test_validators.py` | invoice arithmetic, out-of-range amounts, and the security-ticket priority rule |
| `tests/unit/test_policies.py` | repair budget, repeated-signature stop |
| `tests/unit/test_registry.py` | the three v1 schemas, missing schema, disabled schema |
| `tests/unit/test_prompt_builder.py` | `<source_text>` wrapping, delimiter rewrite, and repair feedback |
| `tests/unit/test_encryption.py` | AES-GCM round trip, key length, and associated data |
| `tests/unit/test_config.py` | `.env.example` loads, comma-separated and JSON `API_KEYS`, production refuses published secrets |
| `tests/unit/test_api_key_auth.py` | blank keys rejected, an empty bearer rejected |
| `tests/unit/test_logging.py` | bearer tokens and secret-shaped extras are scrubbed |
| `tests/integration/test_orchestrator.py` | first-try success, JSON repair, invoice repair, no-progress stop, truncated `finish_reason` |
| `tests/integration/test_api_routes.py` | health (`database` is `in_memory`), schema list, generation, per-key idempotency, metrics |
| `tests/integration/test_request_body_limit.py` | raw body cap, and an `input` at the 100 KiB limit versus one byte over |

The OpenAI adapter is about `30%` covered on that report. `SQLAlchemyGenerationRepository` is not what `get_repository()` constructs.

---

## Troubleshooting

| What you see | What is going on | What to do |
| :--- | :--- | :--- |
| `cd: validated-JSON-Agent: No such file or directory` | The clone directory is `validated-JSON-agent` | `cd validated-JSON-agent` |
| `APP_ENV=production` and startup names the published demo keys or the published AES key | Production refuses the values shipped in source, `.env.example`, and `docker-compose.yml` | For local work leave `APP_ENV=development`. For a real deployment set `API_KEYS` and `IDEMPOTENCY_ENCRYPTION_KEY` to values that are not the published ones |
| `api_keys must not contain blank entries` | A comma-separated value has an empty segment, or a JSON array contains `""` | Remove the blank entry. An empty allowlist is also rejected |
| `sh: source: not found` | `/bin/sh` has no `source` | `. .venv/bin/activate` |
| `POST /v1/generations` returns 502 `PROVIDER_AUTH_ERROR` | The server called OpenAI and the key was rejected. This is what the default key and `your-openai-api-key-here` do | Use `make demo` for the offline pipeline. Put a real key in `OPENAI_API_KEY` only when you mean to spend money |
| `make dev` does not listen, or the port is busy | The recipe always binds `127.0.0.1:8000` | Stop the other process on 8000, or run uvicorn yourself on another port |
| `/health/ready` says `"database": "in_memory"` | That is the repository in use. The handler does not open `DATABASE_URL` | Expect the in-memory store. A restart clears audit and idempotency rows |
| Changing `REQUEST_DEADLINE_SECONDS` or `MAX_VALIDATION_REPAIRS` changes nothing | Those repair keys are not settings. The deadline setting is not passed into `RetryBudget` | The loop keeps the dataclass defaults (60s, 2 repairs, 5 calls) |
| `/metrics` is a redirect | The mount is `/metrics/` | Follow the redirect. The body includes `python_*` and `structured_generation_*`. The gateway series move when a generation runs |
| `docker compose up` restarts the gateway | Compose sets `APP_ENV=production` with the published demo secrets, and the app ignores Postgres | Use `make dev` |

---

## Read next

* [docs/architecture.md](docs/architecture.md) — trust layers, the intended split between provider retries and validation repair, and the metadata-only audit. The provider-retry half is not what `orchestrator.py` does today.
* [docs/decisions/](docs/decisions/) — ADRs for the choices behind the code:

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

* [docs/design/original-implementation-spec.md](docs/design/original-implementation-spec.md) — the original design spec. It may be out of date. The header still says implementation has not started.
* [docs/PLAN.md](docs/PLAN.md) — follow-up work for students, including an offline provider for `POST /v1/generations`. None of that list is implemented. A generation on the HTTP route still needs a real `OPENAI_API_KEY`.

---

## Makefile

| Target | What it runs |
| :--- | :--- |
| `make install` | `uv venv .venv --python '>=3.12' --allow-existing`, then `uv pip install -e ".[dev]"`. A second run reuses `.venv` |
| `make dev` | uvicorn with reload on `127.0.0.1:8000` |
| `make test` | `pytest --cov=structured_output_gateway tests/` |
| `make lint` | `ruff check src tests` |
| `make format` | `ruff format src tests` |
| `make typecheck` | `mypy src tests` |
| `make demo` | `python demo.py` |
| `make docker-up` | `docker compose up --build -d` (see the limits above) |
| `make clean` | caches and build output |

The installed console script `gateway` calls `structured_output_gateway.main:run`, which does read `HOST`, `PORT`, and `APP_ENV`.

---

## License

[MIT](LICENSE). Copyright Pranjulya Bajpai.
