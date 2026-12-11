# Structured Output Gateway

A FastAPI service that returns model JSON only after a strict parse, a Pydantic check, and a business-rule check have all passed.

This page describes the code on `main`. One open pull request, [#38](https://github.com/pranjulya/validated-JSON-agent/pull/38), only adds a missing import in a readiness test. It does not change the behavior below.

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

* **Parse untrusted model text** into exactly one JSON object. Empty output, `NaN`, `Infinity`, a non-finite number such as `1e309`, a nesting depth past 64, duplicate object keys, and a non-object root are rejected. A leading markdown fence is stripped first (`src/structured_output_gateway/application/parser.py`). Duplicate keys are `JSON_PARSE_ERROR` / `DUPLICATE_KEY`. That rejection depends on pull request [#40](https://github.com/pranjulya/validated-JSON-agent/pull/40). See [How validation works](#how-validation-works).
* **Use a Pydantic model as the contract**, then publish that model as JSON Schema for callers and as a provider-safe projection for OpenAI `response_format` (`domain/schemas/`, `domain/schema_projection.py`).
* **Write business rules a schema cannot express.** Invoice money is checked with `Decimal` (line total, subtotal, and total, with a `0.01` tolerance). A `security` support ticket must be `high` or `urgent` (`domain/validators/`).
* **Repair inside a budget, then stop.** A failed check is sent back as issue codes. The loop stops after the configured repair budget, when the same failure signature repeats, when the deadline passes, or when the provider-call cap is hit (`application/orchestrator.py`, `domain/policies.py`). A completion whose `finish_reason` is `length` is treated as truncated and is not returned as success.
* **Retry transient provider failures separately** when a real OpenAI key is configured. `ResilientProviderWrapper` retries HTTP 429, timeouts, and unavailable responses with jittered backoff (`infrastructure/providers/resilience.py`). That path is not used by the offline demo provider.
* **Put an HTTP edge in front of that loop:** a bearer allowlist, a cap on the raw request body and on the UTF-8 size of `input`, request ids, and an optional idempotency replay (`api/routes/generations.py`, `main.py`).
* **Audit the request.** On startup the app opens `DATABASE_URL` (SQLite file by default, PostgreSQL in Compose) and writes metadata only. `demo.py` and the tests use the in-memory repository instead.

---

## The problem

A model often returns something that looks like JSON and is still wrong: a missing field, a string where a number belongs, or an invoice whose line items do not add up to the total. Calling code that does `json.loads` and hopes will store that object.

This gateway sits between the caller and the model.

1. It asks the provider for JSON that matches a registered schema (`customer_profile`, `invoice_extraction`, or `support_ticket`, each at version `1`).
2. It parses the text itself. A `parsed_json` dict from the provider is serialized with `allow_nan=False` and run through that same strict parser. It is not trusted as-is.
3. It validates the object with the Pydantic model (`extra="forbid"`).
4. It runs the business validator for that schema.
5. It returns the canonical object from `model_dump(mode="json")` only when every step passed. The audit row is written before the provider call and updated after success or failure.

You do not post your own JSON Schema. Three schemas ship in the registry.

---

## Quick start

You need `git`, `make`, and [uv](https://github.com/astral-sh/uv). `make install` creates `.venv` when it is missing, with a CPython that satisfies `requires-python` (`>=3.12`), and installs the package with the `dev` extra. The recipe is `uv venv .venv --python '>=3.12' --allow-existing`, then `uv pip install -e ".[dev]"`. `--allow-existing` keeps a `.venv` that is already there, so a second `make install` succeeds and does not wipe installed packages. Do not pass `--clear`. uv downloads an interpreter if none that satisfies `>=3.12` is already installed.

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

A JSON array is parsed as JSON. `API_KEYS='["k1","k2"]'` loads as the two keys `k1` and `k2`. A blank entry, in either a comma-separated list or a JSON array, refuses to start. Empty segments are not dropped.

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
| 3 | The prompt builder wraps the user text in `<source_text>` tags. Tags inside that text that look like `<source_text>` or `<prior_output>` are rewritten to square brackets so they cannot close the wrapper. The mock returns a normal profile. That does not prove a live model will ignore other instructions inside the text |
| 4 | The registry lists `customer_profile`, `invoice_extraction`, and `support_ticket`, each at version `1` |

`make test` does not call OpenAI. The HTTP tests inject `MockProvider` except for one test that uses `DemoProvider`.

**`POST /v1/generations` uses `DemoProvider` when no real key is configured.** `PROVIDER_MODE=auto` (the default) selects it when `OPENAI_API_KEY` is empty or one of `mock-key`, `mock-openai-key`, or `your-openai-api-key-here`. `PROVIDER_MODE=mock` forces `DemoProvider` even when a real key is set. `PROVIDER_MODE=openai` forces the OpenAI adapter even if the key is empty. `DemoProvider` is a regex extractor, not an LLM, and it does not need a paid key. Unparseable input becomes `{}`, which fails schema validation and ends as `VALIDATION_RETRY_EXHAUSTED`.

This request is what the demo provider returns for a well-formed invoice. The JSON field `request_id` is the `X-Request-ID` you sent, or `req_` plus 16 hex characters when you omit that header. The same value is also the `X-Request-ID` response header.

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
  "request_id": "req_0123456789abcdef",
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
raw body <= MAX_PAYLOAD_BYTES + 4096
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
  envelope tags inside the untrusted text are rewritten
        |
        v
provider.generate
  no real key: DemoProvider (regex, no network)
  real key:    ResilientProviderWrapper around the OpenAI adapter
  demo.py:     MockProvider (scripted text)
        |
        v
finish_reason "length" -> truncated, repair (the text is not trusted)
        |
        v
1. Parse          one JSON object
                  (a parsed_json dict is serialized and checked again)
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

* serializes a provider-supplied `parsed_json` dict with `allow_nan=False` and parses that text again. `NaN`, `Infinity`, and values that are not JSON fail here
* rejects empty or whitespace-only text (`EMPTY_OUTPUT`)
* if the trimmed text starts with a markdown fence, removes that opening fence (an optional `json` tag included) and removes a closing fence when it is the end of the text
* rejects provider text larger than 1 MiB (`OUTPUT_TOO_LARGE`)
* rejects object or array nesting deeper than 64 (`NESTING_TOO_DEEP`). Braces inside strings are not counted
* rejects the tokens `NaN`, `Infinity`, and `-Infinity`, and a number that overflows to a non-finite float such as `1e309` (`MALFORMED_JSON_SYNTAX`)
* rejects duplicate object keys at any depth (`JSON_PARSE_ERROR`, detail code `DUPLICATE_KEY`). `{"a": 1, "a": 2}` does not parse
* requires the root to be an object (`INVALID_ROOT_TYPE` for an array or a scalar)
* surfaces other `json.loads` failures as `MALFORMED_JSON_SYNTAX`

Duplicate object keys are rejected. A repeated name in the root object, in a nested object, or in an object inside an array is `JSON_PARSE_ERROR` with detail code `DUPLICATE_KEY`. This depends on pull request [#40](https://github.com/pranjulya/validated-JSON-agent/pull/40), which restores the `object_pairs_hook` check from pull request #17.

The parser does not read `finish_reason`. The orchestrator does. A completion whose `finish_reason` is `length` is a truncated attempt (`TRUNCATED_OUTPUT`), even when the text is still valid JSON. That attempt is not returned as success. A later repair whose `finish_reason` is `stop` can still succeed.

Pydantic models use `extra="forbid"` and strip surrounding whitespace on strings. `age` is `StrictInt | None` with bounds 0 through 130. A string, a bool, or a float is not coerced into an age. Email must already be a bare address: a display name, or a domain `EmailStr` would rewrite, is rejected. Invoice dates must be real calendar dates in `YYYY-MM-DD` form. A datetime is rejected. Currency must match `^[A-Z]{3}$` and is not case-folded. Invoice quantities are decimal strings with at most 3 fractional digits, at most 20 significant digits, and must be greater than zero. Invoice money fields are decimal strings with at most 2 fractional digits, at most 20 significant digits, and must be zero or greater.

Business checks that run after the model accepts the object:

| Schema | Issue code | Rule |
| :--- | :--- | :--- |
| `customer_profile:1` | `CUSTOMER_NAME_EMPTY` | name still empty after trim |
| `invoice_extraction:1` | `INVOICE_LINE_TOTAL_MISMATCH` | `line_total` differs from `quantity * unit_price` by more than `0.01` (`ROUND_HALF_UP` to cents) |
| `invoice_extraction:1` | `INVOICE_SUBTOTAL_MISMATCH` | `subtotal` differs from the sum of line totals by more than `0.01` |
| `invoice_extraction:1` | `INVOICE_TOTAL_MISMATCH` | `total` differs from `subtotal + tax` by more than `0.01` |
| `invoice_extraction:1` | `INVOICE_AMOUNT_OUT_OF_RANGE` | the arithmetic does not fit the working decimal context |
| `support_ticket:1` | `SECURITY_TICKET_PRIORITY_TOO_LOW` | `category` is `security` and `priority` is not `high` or `urgent` |

When the repair budget stops on a validation failure, the HTTP code is `VALIDATION_RETRY_EXHAUSTED` (422). The `details` array carries the last issue codes. Parse and schema failures are not returned as their own top-level codes after the loop finishes. The message is `The service could not produce trusted output matching the requested schema and business rules.`

An invoice repair message looks like `Declared total (999.00) does not match subtotal (350.00) + tax (35.00) = 385.00.`

---

## API

`/v1/*` requires `Authorization: Bearer <key>`. The key must be in `API_KEYS`. With no `.env`, and with `APP_ENV` left at `development`, the allowlist is `sk-gateway-demo-key-12345` and `sk-gateway-prod-key-67890`. Those strings are the defaults in source. They are fine on localhost. Compose publishes the gateway and Postgres on `127.0.0.1` only. The image process itself listens on `0.0.0.0`, so do not publish that port while the demo keys are still configured. `APP_ENV=production` refuses to start while either published demo key, or the published AES key, is still configured.

The id stored with an idempotency record is the hex HMAC-SHA256 of the full bearer token, keyed with `IDEMPOTENCY_ENCRYPTION_KEY`. It is not a prefix of the key. The two default keys do not share a cache.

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

HTTP 401. A key that is not on the allowlist uses the message `Provided API key is not authorized.` A header that is not `Bearer <key>` uses `Invalid Authorization format. Expected 'Bearer <key>'.` A blank token uses the same "not authorized" message.

### Describe one schema version

```bash
curl -sS http://127.0.0.1:8000/v1/schemas/customer_profile/versions/1 \
  -H "Authorization: Bearer sk-gateway-demo-key-12345"
```

The body includes `schema_name`, `schema_version`, `title` (`Customer Profile Extraction`), `description`, `lifecycle` (`active`), `max_output_tokens` (`1000`), `json_schema`, and `examples`. The registered example output is:

```json
{ "name": "John Smith", "email": "john@example.com", "age": 35 }
```

`invoice_extraction` version `1` allows up to 3000 output tokens. `support_ticket` version `1` allows 1500. A positive-integer version that is not registered, such as `9`, returns 404 `SCHEMA_NOT_FOUND`. On this describe route, a version that is not a positive integer string fails while the key is built and becomes 500 `INTERNAL_ERROR`. `POST /v1/generations` rejects that same string earlier, as 422 `REQUEST_VALIDATION_ERROR`.

### Generate

Request fields:

| Field | Required | Meaning |
| :--- | :---: | :--- |
| `schema_name` | yes | `customer_profile`, `invoice_extraction`, or `support_ticket` |
| `schema_version` | yes | `"1"` |
| `input` | yes | source text. Blank text is 422. UTF-8 length over `MAX_PAYLOAD_BYTES` is 413 |
| `provider` | no | default `"default"`. Stored on the audit row. The HTTP app has one live provider, chosen by `PROVIDER_MODE` and `OPENAI_API_KEY` |
| `model` | no | default `"default"`, which the OpenAI adapter sends as `DEFAULT_MODEL_ALIAS`. Any other string is sent as the model name. `DemoProvider` ignores it |

The success body for a customer profile has the same shape as the invoice example above, including `request_id`. The tests produce one by swapping in `MockProvider` with `{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}`. `make dev` with the demo provider will not return that object unless the input text matches the regex (a capitalized name and an email).

`support_ticket:1` fields are `title` (5–200 characters), `category` (`billing`, `technical`, `account`, `security`, `other`), `priority` (`low`, `medium`, `high`, `urgent`), and `description` (10–4000 characters).

Other bodies:

| Request | HTTP | Code |
| :--- | :---: | :--- |
| raw body larger than `MAX_PAYLOAD_BYTES + 4096` | 413 | plain text `Content Too Large` (not the JSON error envelope) |
| `input` whose UTF-8 size is greater than `MAX_PAYLOAD_BYTES` (102400), while the raw body still fits | 413 | `PAYLOAD_TOO_LARGE` |
| `input` is whitespace | 422 | `REQUEST_VALIDATION_ERROR` (`Input text cannot be empty or whitespace.`) |
| body omits `schema_version` or `input` | 422 | `REQUEST_VALIDATION_ERROR` (`Request body failed validation.`), details `REQUEST_FIELD_INVALID` |
| `schema_version` is not a positive integer string, or `schema_name` is blank | 422 | `REQUEST_VALIDATION_ERROR` |
| `schema_name` `nope` and `schema_version` `"1"` | 404 | `SCHEMA_NOT_FOUND` |

The app sets FastAPI `max_body_size` to `max_payload_bytes + 4096`. That check runs before Pydantic reads the JSON, so a huge extra field or a huge `schema_name` cannot skip the cap. The route still measures the decoded `input` field on its own.

### Idempotency

Send `Idempotency-Key` when a client retry must not call the provider twice.

* Same key, same caller (the HMAC of the full bearer token), and the same JSON body: 200, header `X-Idempotent-Replay: true`, and the stored body. The provider is not called again.
* Same key and a different body: 409 `IDEMPOTENCY_CONFLICT` (`Idempotency key was reused with a different request payload.`).
* The stored body is AES-GCM ciphertext (12-byte nonce plus ciphertext, base64). Associated data is bound to the tag: the caller id, the idempotency-key hash, and the request-body hash. A ciphertext that was not sealed with that associated data is not replayed. Decrypting it returns 500 `INTERNAL_ERROR` (`Cached idempotency payload could not be verified.`). The key is `IDEMPOTENCY_ENCRYPTION_KEY`, a 64-character hex string (32 bytes). The default in source and in `.env.example` is public. `APP_ENV=production` refuses that default.
* Records carry a 24-hour expiry. A read past `expires_at` misses. `make dev` stores rows in the database from `DATABASE_URL` (a SQLite file `./gateway.db` unless you change it). `demo.py` stores them in process memory.

`X-Correlation-ID` is copied onto the outbound provider request. It is not a field in the JSON response.

### Failure codes you can hit

`domain/failures.py` defines more codes than the running loop raises. `RATE_LIMITED_BY_GATEWAY` is never raised. `PROVIDER_RETRY_EXHAUSTED` is not what the orchestrator returns. `FORBIDDEN` and `CONTENT_POLICY_ERROR` are not raised by the routes in this tree.

| Code | HTTP | When the running process returns it |
| :--- | :---: | :--- |
| `AUTHENTICATION_FAILED` | 401 | missing header, bad scheme, or unknown key |
| `PAYLOAD_TOO_LARGE` | 413 | `input` larger than `max_payload_bytes`. A raw body over the separate cap is plain text `Content Too Large`, also 413 |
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
| `INTERNAL_ERROR` | 500 | an exception outside `GatewayError`, including a schema version on the describe route that is not a positive integer string, and an idempotency ciphertext whose tag does not verify |

---

## Configuration

Settings load from the environment and from `.env` in the current directory (`config.py`). Unknown keys are ignored. A blank entry in `API_KEYS` refuses to start. Empty segments are not dropped.

| Variable | Default | What the running process does with it |
| :--- | :--- | :--- |
| `APP_NAME` | `Structured Output Gateway` | Loaded. No caller reads it |
| `APP_ENV` | `development` | `production` refuses the published demo API keys and the published AES key. The `gateway` console script turns reload on only when this is `development`. `make dev` always passes `--reload` |
| `LOG_LEVEL` | `INFO` | Level for the JSON formatter installed at startup |
| `HOST` | `127.0.0.1` | Read only by the `gateway` console script. `make dev` binds `127.0.0.1` |
| `PORT` | `8000` | Read only by the `gateway` console script. `make dev` binds `8000` |
| `API_KEYS` | the two `sk-gateway-…` demo keys | Bearer allowlist. A comma-separated string is split and trimmed. A string that starts with `[` is parsed as a JSON array of strings. A blank entry refuses to start. `APP_ENV=production` refuses the published demo keys |
| `IDEMPOTENCY_ENCRYPTION_KEY` | 64 hex characters, `0123456789abcdef` repeated | AES-GCM key for idempotency payloads, and the HMAC key for the caller id. The default is public. `APP_ENV=production` refuses that default |
| `OPENAI_API_KEY` | `mock-openai-key` | Sent to OpenAI when the adapter is selected. Empty and the placeholders above select `DemoProvider` when `PROVIDER_MODE=auto`. `.env.example` sets this empty |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Prefix for the chat-completions call |
| `DEFAULT_MODEL_ALIAS` | `gpt-4o-mini` | Model name used when the request `model` is `default` or omitted |
| `PROVIDER_MODE` | `auto` | `auto` uses OpenAI only when the key is not a placeholder. `mock` always uses `DemoProvider`. `openai` always uses the OpenAI adapter. No paid key is required for `auto` or `mock` |
| `DATABASE_URL` | `sqlite+aiosqlite:///./gateway.db` | Opened at startup unless a test has already replaced the repository. Tables are created if missing. Compose sets a Postgres URL. The image default is `sqlite+aiosqlite:////data/gateway.db` |
| `REQUEST_DEADLINE_SECONDS` | `60` | Passed into `RetryBudget.deadline_seconds` |
| `MAX_VALIDATION_REPAIRS` | `2` | Passed into the repair budget. Logical attempts still cap the loop at 3 |
| `MAX_PROVIDER_RETRIES` | `2` | Transient retries inside `ResilientProviderWrapper` on the OpenAI path |
| `MAX_TOTAL_PROVIDER_CALLS` | `5` | Orchestrator cap on calls it counts. Wrapper retries are outside this count |
| `MAX_PAYLOAD_BYTES` | `102400` | UTF-8 size of `input`, and the base of the raw-body cap (`max_payload_bytes + 4096`) |

`.env.example` also sets `LOG_LEVEL`, `HOST`, `PORT`, and `POSTGRES_PASSWORD`. The application does not read `POSTGRES_PASSWORD`. Compose reads it from the environment, uses `postgres` when it is unset, and puts that same value in the gateway `DATABASE_URL` and in the Postgres container. Use a URL-safe password.

`alembic` is a direct dependency. There is no `alembic.ini` and no versions directory. Schema creation is `Base.metadata.create_all` inside `SQLAlchemyGenerationRepository.initialize`.

---

## What the process actually runs

These show up in the original spec or in older notes, and they are not what a request does today.

| You might expect | What the code does |
| :--- | :--- |
| The audit store is always in memory | `make dev` and Compose use SQLAlchemy. `demo.py` and the pytest fixtures use `InMemoryGenerationRepository` |
| `/health/ready` always says the database is connected | It pings a SQL repository and then says `connected`. An in-memory repository says `in_memory`. A failed ping is 503 |
| Alembic migrations | No migration project is checked in. Tables are created at startup |
| Provider 429 and timeouts are ignored | On the OpenAI path, `ResilientProviderWrapper` retries them. The demo provider does not use the wrapper. `metadata.provider_retries` stays `0` either way |
| A per-process rate limit | `RATE_LIMITED_BY_GATEWAY` is never raised |
| OpenTelemetry traces | Nothing in `src/` creates spans |
| `docker compose up` refuses the demo keys | Compose defaults `APP_ENV` to `development`, so the published demo keys are accepted. Setting `APP_ENV=production` without replacing `API_KEYS` and `IDEMPOTENCY_ENCRYPTION_KEY` makes the process exit |
| The prompt leaves `<source_text>` inside the user text alone | The builder wraps the text and rewrites `<source_text>` and `<prior_output>` tags inside untrusted text to square brackets |
| The original spec is the current behavior | [docs/design/original-implementation-spec.md](docs/design/original-implementation-spec.md) is the original spec. Its header says the implementation now exists and that the rest of the file is history. It still lists OpenTelemetry and Alembic as the planned stack. Use this README, `docs/architecture.md`, and `src/` |

The JSON log formatter redacts secret-shaped text in the message, in exception text, and in the few extra fields it is willing to copy (`event_name`, `request_id`, `correlation_id`, `client_id_hash`, schema and model names, attempt counters, `failure_code`, `retry_disposition`, `latency_ms`). Assignments such as `password=…`, `Bearer` tokens, and `sk-…` keys become `[REDACTED]`. Any other extra field is replaced with `[REDACTED]` and is not copied through.

---

## Project structure

```text
validated-JSON-agent/
├── demo.py                      # scripted demo (MockProvider, in-memory repo)
├── Makefile
├── pyproject.toml
├── uv.lock
├── .env.example                 # comma-separated API_KEYS; JSON arrays also load
├── Dockerfile                   # SQLite file under /data unless DATABASE_URL is set
├── docker-compose.yml           # gateway + Postgres 16, published on 127.0.0.1
├── .github/workflows/ci.yml     # ruff, mypy, pytest, example-env import, pip-audit
├── src/structured_output_gateway/
│   ├── __init__.py              # __version__ == "1.0.0"
│   ├── main.py                  # FastAPI app, request id, lifespan DB, raw-body cap, /metrics mount
│   ├── config.py                # AppSettings
│   ├── py.typed
│   ├── api/
│   │   ├── dependencies.py      # settings, registry, provider build, auth, caller HMAC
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
│   │   │   ├── logging.py       # JSON formatter with redaction
│   │   │   └── metrics.py       # structured_generation_* collectors
│   │   ├── persistence/
│   │   │   ├── encryption.py    # AES-GCM plus associated data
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
│   │   ├── test_request_body_limit.py
│   │   └── test_sql_repository.py
│   └── unit/
│       ├── test_api_key_auth.py
│       ├── test_config.py
│       ├── test_encryption.py
│       ├── test_logging.py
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
    ├── PLAN.md                  # feature plan; its code snapshot is older than main
    ├── design/
    │   └── original-implementation-spec.md
    └── decisions/               # ADR-001 through ADR-015
```

There is no `tests/fixtures/` directory. `docs/PLAN.md` is in this tree.

---

## Tests

The suite does not call OpenAI and does not need Redis, Postgres, or an API key. SQL repository tests use SQLite. `pytest --collect-only` reports 123 tests. On this tree one of them errors until pull request #38 is merged: `test_health_ready_reports_in_memory_backend_honestly` calls `get_repository` and does not import it. That pull request adds the import and does not change the count. With the import, the same 123 tests pass. `make test` runs `pytest` with coverage. The coverage number is printed. Nothing fails the run because coverage is under a threshold. CI runs `ruff check`, `ruff format --check`, `mypy` (targets come from `pyproject.toml`: `src` and `tests`), and plain `pytest`, then imports the app with `.env.example` copied to `.env`, then `pip-audit`. There is no secret scan in `.github/workflows/ci.yml`.

```bash
. .venv/bin/activate
pytest
ruff check src tests
ruff format --check src tests
mypy src tests
```

| File | What it locks in |
| :--- | :--- |
| `tests/unit/test_parser.py` | one object, fence stripping, empty input, bad syntax, array root, `NaN` / `Infinity`, overflow to a non-finite float, nesting depth, the 1 MiB cap, a pre-parsed dict revalidated, and duplicate object keys rejected as `DUPLICATE_KEY`. The duplicate-key case depends on pull request [#40](https://github.com/pranjulya/validated-JSON-agent/pull/40) |
| `tests/unit/test_schemas.py` | field bounds, `StrictInt` age, and values the models must not coerce or rewrite |
| `tests/unit/test_validators.py` | invoice arithmetic, amounts outside the decimal range, and the security-ticket priority rule |
| `tests/unit/test_policies.py` | repair budget and the repeated-signature stop |
| `tests/unit/test_registry.py` | the three v1 schemas, a missing schema, a disabled schema |
| `tests/unit/test_prompt_builder.py` | `<source_text>` wrapping, repair feedback, and delimiter neutralization |
| `tests/unit/test_encryption.py` | AES-GCM round trip, key length, and ciphertext bound to the caller and the request |
| `tests/unit/test_config.py` | comma-separated and JSON-array `API_KEYS`, production refusal of published secrets, `PROVIDER_MODE` |
| `tests/unit/test_api_key_auth.py` | blank tokens, a blank allowlist entry, and a compare that checks every key |
| `tests/unit/test_logging.py` | secrets redacted in the message, extras, and exception text |
| `tests/unit/test_resilience.py` | one transient failure is retried |
| `tests/unit/test_schema_projection.py` | provider schemas drop keywords OpenAI strict mode rejects |
| `tests/integration/test_orchestrator.py` | first-try success, JSON repair, invoice repair, no-progress stop, the configured deadline, `finish_reason=length`, and a deeply nested payload |
| `tests/integration/test_api_routes.py` | health, schema list, generation, idempotency replay per caller, bound ciphertext, and the demo-provider invoice |
| `tests/integration/test_request_body_limit.py` | the raw-body cap and the `input` field cap |
| `tests/integration/test_sql_repository.py` | a SQL lifecycle and idempotency expiry |

---

## Troubleshooting

| What you see | What is going on | What to do |
| :--- | :--- | :--- |
| `cd: validated-JSON-Agent: No such file or directory` | The clone directory is `validated-JSON-agent` | `cd validated-JSON-agent` |
| You already have a `.venv` and want to install again | `make install` passes `--allow-existing`, so the directory is reused | Run `make install` again. It does not delete packages. Remove `.venv` yourself only when you want a new one |
| `APP_ENV=production` and startup names the published demo keys or the published AES key | Production refuses the values shipped in source and `.env.example` | For local work leave `APP_ENV=development`. For a real deployment set `API_KEYS` and `IDEMPOTENCY_ENCRYPTION_KEY` to values that are not the published ones |
| Settings fail because an `API_KEYS` entry is blank | Blank entries are rejected in both the comma-separated form and a JSON array | Use `key-a,key-b` or `["key-a","key-b"]` with no empty slots |
| `sh: source: not found` | `/bin/sh` has no `source` | `. .venv/bin/activate` |
| `POST /v1/generations` returns 422 `VALIDATION_RETRY_EXHAUSTED` with no API key | The demo provider's regex did not find the fields, so the pipeline rejected `{}` | Use the invoice sentence in [Run without a paid key](#run-without-a-paid-key), or `make demo` for the scripted repair |
| `POST /v1/generations` returns 502 `PROVIDER_AUTH_ERROR` | `PROVIDER_MODE` selected OpenAI and the key was rejected | Leave the key empty for the demo provider, set `PROVIDER_MODE=mock`, or set a real key |
| `make dev` does not listen, or the port is busy | The recipe always binds `127.0.0.1:8000` | Stop the other process on 8000, or run uvicorn yourself on another port |
| `/health/ready` is 503 `Audit database unreachable` | The SQL repository could not be pinged | Check `DATABASE_URL`. The default file is `./gateway.db` in the working directory |
| Changing `MAX_VALIDATION_REPAIRS` above 2 changes nothing | Logical attempts are hard-capped at 3 | Lower the setting to tighten the loop. The extra repairs are not reachable |
| `/metrics` is a redirect | The mount is `/metrics` and Prometheus serves `/metrics/` | Follow the redirect. The body includes `python_*` and `structured_generation_*` |
| `POST` returns plain text `Content Too Large` | The raw body is over `MAX_PAYLOAD_BYTES + 4096` | Shrink the JSON. A too-long `input` that still fits the raw cap is JSON `PAYLOAD_TOO_LARGE` instead |
| `docker compose up` cannot bind port 5432 | Compose publishes Postgres on `127.0.0.1:5432` | Stop the other Postgres, or change the host port |
| `docker compose up` with `APP_ENV=production` restarts the gateway | The published demo secrets are still in the environment | Leave `APP_ENV=development` for a local stack, or replace both secrets |

---

## Docker

```bash
docker compose up --build -d
curl -sS http://127.0.0.1:8000/health/ready
```

Compose runs the gateway with PostgreSQL 16 and publishes `127.0.0.1:8000` and `127.0.0.1:5432`. Those ports are not bound on every interface. Inside the gateway container the process still listens on `0.0.0.0`, which is what lets Docker forward the published port. `DATABASE_URL` points at that database, and the gateway uses it. `POSTGRES_PASSWORD` comes from the environment (default `postgres`, also set in `.env.example`) and is placed in both the Postgres setting and the gateway URL. `APP_ENV` defaults to `development`, `OPENAI_API_KEY` defaults to empty (demo provider), and the demo bearer keys are the published ones. Stop any local Postgres on `5432` first.

The image without Compose uses SQLite at `/data/gateway.db` and listens on `0.0.0.0:8000`.

---

## Read next

* [docs/architecture.md](docs/architecture.md) — trust layers and the metadata-only audit. Where it disagrees with this README, follow the code under `src/`.
* [docs/decisions/](docs/decisions/) — ADRs for the choices behind the code. The code wins where an ADR describes a path this tree does not take.
* [docs/PLAN.md](docs/PLAN.md) — a feature plan for later work. Its snapshot of the code is older than `main`. Follow `src/` where they disagree.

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

* [docs/design/original-implementation-spec.md](docs/design/original-implementation-spec.md) — the original design spec. The header says the implementation now exists. The rest of that file is history.

---

## Makefile

| Target | What it runs |
| :--- | :--- |
| `make install` | `uv venv .venv --python '>=3.12' --allow-existing`, then `uv pip install -e ".[dev]"`. A second run keeps the existing `.venv` |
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
