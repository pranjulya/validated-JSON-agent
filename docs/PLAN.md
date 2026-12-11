# Feature plan for student contributors

**None of these are implemented in this PR.**

This pull request adds this document and nothing else. `src/` and `tests/` are unchanged. Each feature below is a later pull request. Pick one feature, wait for any design decision it names, and implement only that feature.

Audience: students (freshers and engineers with one to two years of experience) who fork this repository and need to run it locally in a few steps. Rank is learning value: what you practice by building it, with the local-run path first so later work does not need a paid API key.

Effort: **S** is about a day once you have read the module, **M** is a few days across more than one module, **L** is a week-scale change (a new subsystem or a migration history).

## Where the current code stands

The gateway is a FastAPI app. A request is authenticated, a versioned schema is resolved, a `RECEIVED` audit row is written, an OpenAI-compatible adapter is called, and the body is accepted only after the strict parser, a Pydantic model, and a business validator all pass. Those layers are described in `docs/architecture.md`. Decisions that already constrain this plan live in `docs/decisions/` (ADR-001 through ADR-015).

`Implementation.md` is a pre-build spec. Its header still says implementation has not started. Trust the code and the ADRs when they disagree with that file.

A few facts the features below start from:

- `get_provider()` in `src/structured_output_gateway/api/dependencies.py` always constructs `OpenAIStructuredOutputAdapter`. `demo.py` uses `MockProvider` and never goes through HTTP, so the script runs offline and `POST /v1/generations` does not.
- `get_repository()` always returns `InMemoryGenerationRepository`. `DATABASE_URL` is stored on `AppSettings` and never read. `SQLAlchemyGenerationRepository` exists and is never constructed. `alembic` is a dependency in `pyproject.toml` and there is no `alembic.ini`. `GET /health/ready` returns `"database": "connected"` without using the repository (`api/routes/health.py`).
- `RetryBudget()` is built in `application/orchestrator.py` with dataclass defaults. `REQUEST_DEADLINE_SECONDS` is a real setting and is not passed in. `MAX_VALIDATION_REPAIRS`, `MAX_PROVIDER_RETRIES`, and `MAX_TOTAL_PROVIDER_CALLS` appear in `.env.example` and are not fields on `AppSettings` (`extra="ignore"` drops them). `MAX_PAYLOAD_BYTES` is enforced.
- Terminal success retries `complete_success` up to three times and then raises `PERSISTENCE_ERROR` (ADR-007). Terminal failure wraps `complete_failure` in `except Exception: pass`, so a failed write leaves the row `RECEIVED`.
- Idempotency reads a record, calls the provider, then inserts. Nothing locks the key while the first call is in flight. The SQL model indexes `idempotency_key_hash` and does not mark `(client_id, idempotency_key_hash)` unique.
- `SchemaProjector` drops `title`, forces `additionalProperties: false`, and marks every property required. Provider schemas still carry `format`, length and numeric bounds, `anyOf`, `default`, and `$ref`. Startup checks that the registry is non-empty and does not walk those keys (ADR-014).
- `ResponseParser` strips a leading `` ```json `` or `` ``` `` fence. ADR-010 and the README say the parser rejects prose and markdown. `tests/unit/test_parser.py::test_parse_markdown_wrapped_json` expects a closed fence to parse.
- `openai_base_url` is any string. The adapter POSTs `{base_url}/chat/completions` with the server's provider key. The caller can also set `model`.
- `create_app()` leaves `/docs` and `/openapi.json` on in every environment. `/metrics` has no auth dependency.
- Runtime dependencies in `pyproject.toml` are minimum floors. There is no lockfile on `main`.

## Overlap with open pull requests

Reconcile these before writing code. Stacking a second implementation on top of a merged one will fight the tests.

| PR | What it already attempts | Features in this plan |
| --- | --- | --- |
| [#11](https://github.com/pranjulya/validated-JSON-agent/pull/11) (`claude/pensive-goldberg-m7vrdv`) | Comma-separated `API_KEYS` startup fix; SQLAlchemy repository from `DATABASE_URL` with `create_all` (the Alembic dependency is removed); `/health/ready` pings the database; `PROVIDER_MODE=auto\|mock\|openai` and a regex `DemoProvider`; budget settings wired into the loop; some provider-schema keywords stripped (`title`, `default`, `minLength`, `maxLength`); Prometheus counters wired; production refuses the demo secrets. | 1, 2, and parts of 5 and 6 |
| [#12](https://github.com/pranjulya/validated-JSON-agent/pull/12) (`claude/admiring-ramanujan-5t0kmf`) | Contains all of #11, plus a README rewrite and a committed `uv.lock`. | 1, 2, parts of 5 and 6, and most of 11 |

Items 1 and 2 overlap #11 and #12 directly. If either PR merges, do not add another offline provider or another way to create tables. Re-read the merged code, list the acceptance criteria below that are still open, and implement only the gap. #11 and #12 create tables with `create_all` and drop Alembic. This plan uses Alembic. Decision D2 picks one. Shipping both will produce two schema stories.

#11 also wires budget numbers (feature 5) and strips a few schema keywords (part of feature 6). After it merges, those features become "close the remaining acceptance criteria", not a rewrite.

Nearby bug-fix PRs that this plan does not replace:

- [#15](https://github.com/pranjulya/validated-JSON-agent/pull/15) turns on transient provider retries. Feature 5 only passes caps into `RetryBudget`. It does not implement the retry loop.
- [#16](https://github.com/pranjulya/validated-JSON-agent/pull/16) applies `REQUEST_DEADLINE_SECONDS`. Feature 5 includes passing that value in. It does not also wrap the provider call in the remaining time unless D10 says those PRs will not land.
- [#20](https://github.com/pranjulya/validated-JSON-agent/pull/20) stops `/health/ready` from saying `"connected"` for the in-memory repository. Feature 2 keeps that honesty and adds a real ping once SQL is the process repository.

## Suggested build order

Rank is learning value, not the order you should merge. A safe order that respects dependencies:

1. Feature 1 (offline HTTP). Then you can exercise every later feature with `curl` and no key.
2. Feature 11 if #12 has not merged (a lockfile makes every later install repeatable). It is independent, so it can also go first.
3. Feature 5 (budget knobs), after checking #11, #15, and #16.
4. Feature 2 (SQLAlchemy, Alembic, readiness), then feature 3 (failure audit), then feature 4 (in-flight idempotency).
5. Feature 7 once D3 is decided, then feature 6 (projection). Feature 8 (golden set) after those two, so the fixtures match the contract.
6. Feature 9 (provider URL allowlist) and feature 10 (docs and metrics auth).
7. Feature 12 only if D9 says streaming is in scope.

## Ranked features

### 1. Select an offline provider for the HTTP API

Source: review LR-03. Rank 1 is fixed: students cannot learn the HTTP path while it requires a paid key.

**Why this teaches something.** The provider is already a port (`LLMProviderPort`). The process still hard-wires one adapter in the composition root. You practice choosing an implementation from configuration, keeping a script (`demo.py`) and an HTTP app on the same port, and telling the truth in the README about which path needs a live model. You also practice a fixture double: a recorded response is a test, a regex that "extracts" an invoice teaches the wrong lesson about validation.

**Today.** With no `.env`, `POST /v1/generations` returns 502 `PROVIDER_AUTH_ERROR` because the adapter calls OpenAI with `mock-openai-key`. `.env.example` sets `OPENAI_API_KEY=your-openai-api-key-here`, which the provider also rejects. Compose defaults the key to `mock-key`.

**Acceptance criteria** (these match suggested decision D1; if the owner picks another shape, rewrite the criteria in the feature PR before coding):

- A documented setting selects the provider. Suggested names: `PROVIDER_MODE=auto|offline|openai`.
- `auto` uses the offline provider when `OPENAI_API_KEY` is unset or still a known placeholder (`mock-openai-key`, `your-openai-api-key-here`, `mock-key`). A non-placeholder key uses `OpenAIStructuredOutputAdapter`.
- The offline provider implements `LLMProviderPort` and returns checked-in fixture JSON for each shipped schema (`customer_profile`, `invoice_extraction`, `support_ticket`). It does not parse the caller's text with regular expressions.
- The README `POST /v1/generations` example, run with the documented local steps and no paid key, returns 200 and a body that has passed the real parser, Pydantic model, and business validator.
- `APP_ENV=production` refuses to start in `offline` or `auto` mode, so `docker-compose.yml` (which sets `APP_ENV=production`) cannot silently skip the real provider.
- `demo.py` still runs with no key.
- A unit test covers mode selection. An API test posts one generation with the offline provider and asserts 200 plus zero calls to an HTTP base URL.

**Files likely touched.** `src/structured_output_gateway/config.py`, `src/structured_output_gateway/api/dependencies.py`, `src/structured_output_gateway/infrastructure/providers/mock_provider.py` or a new fixture provider next to it, a new `tests/fixtures/` directory (the README mentions one; it is not in the tree), `.env.example`, `README.md`, `tests/integration/test_api_routes.py`, a new `tests/unit/test_config.py`.

**Effort.** M.

**Dependencies.** None in code. Reconcile with #11 and #12 first (D1, D12). Blocked on D1 before you invent a second demo provider.

### 2. Wire SQLAlchemy, Alembic, and a real readiness check

Source: review LR-04.

**Why this teaches something.** The repository port, the SQLAlchemy class, the `DATABASE_URL` setting, the Alembic dependency, and the Compose Postgres service are four separate promises. Wiring them teaches a session-per-operation engine, a migration as the schema contract, and a readiness probe that checks the dependency it names (ADR-011: probe the database and the registry, never the LLM).

**Today.** `SQLAlchemyGenerationRepository.__init__` takes a single `AsyncSession` and is never called. Restarting the process drops every audit row. A dead `DATABASE_URL` still produces `"database": "connected"`.

**Acceptance criteria** (match D2):

- The process builds `SQLAlchemyGenerationRepository` from `DATABASE_URL` (SQLite via `aiosqlite`, Postgres via `asyncpg`). Each operation opens and closes its own session. A request does not share one long-lived session.
- An Alembic environment (`alembic.ini`, `alembic/env.py`, `alembic/versions/`) creates `generation_requests`, `generation_attempts`, `validation_failures`, and `idempotency_records` from the models in `infrastructure/persistence/models.py`. `Base.metadata.create_all` is not called on startup.
- The documented local path includes one migration command (a `Makefile` target is welcome). After that command, a generation writes a row that is still there after the process restarts.
- `GET /health/ready` runs a real check (`SELECT 1` or a port method that does that). Unreachable database: HTTP 503 and a body that does not say the database is connected. Reachable database: HTTP 200. Empty registry: still 503, as today.
- `GET /health/live` does not touch the database.
- If #20 has merged, the in-memory backend (tests, or an explicit URL the owner still allows) keeps reporting a non-connected label. This feature must not put `"connected"` back on a repository that was not pinged.
- Integration tests use a temporary SQLite file. They cover a round trip and a readiness failure against a closed port or a bad URL. Postgres in Compose stays the documented full-stack path.

**Files likely touched.** `src/structured_output_gateway/api/dependencies.py`, `src/structured_output_gateway/main.py` (engine lifespan), `src/structured_output_gateway/infrastructure/persistence/repository.py`, `src/structured_output_gateway/ports/repository.py` (a ping method), `src/structured_output_gateway/api/routes/health.py`, new `alembic.ini` and `alembic/`, `.env.example`, `Makefile`, `README.md`, `tests/integration/test_api_routes.py`, a new SQL integration test. `pyproject.toml` already depends on `alembic`, `aiosqlite`, and `asyncpg`.

**Effort.** L.

**Dependencies.** None strictly. Do this before features 3 and 4 if you want one repository implementation. Reconcile with #11, #12, and #20 (D2, D12).

### 3. Keep audit records, and always write the failure

Source: review SEC-08. The durable store is feature 2. This feature is the audit protocol on top of that store.

**Why this teaches something.** ADR-007 says a trusted result is not returned unless the terminal audit write commits, and a request fails closed when the initial `RECEIVED` write fails. The success path already retries three times. The failure path swallows every exception. You practice making both ends of the same policy real, and you see why `except Exception: pass` leaves a row stuck at `RECEIVED` forever.

**Today.** `record_request_received` failures raise `PERSISTENCE_ERROR`. `complete_success` retries three times, then raises `PERSISTENCE_ERROR` and withholds the payload. `complete_failure` ignores errors. The in-memory repository forgets everything on restart (fixed for real by feature 2). Two extra gaps are owner decisions, not part of the default slice: the client may supply `X-Request-ID`, and that value is the audit primary key; the input fingerprint is an unsalted SHA-256 of the raw text.

**Acceptance criteria:**

- When `complete_failure` raises once and then succeeds, the row ends `FAILED` with the terminal failure code, and the client still receives that failure code.
- When `complete_failure` keeps failing, the client receives `PERSISTENCE_ERROR` (HTTP 503) and the public message stays the stock persistence message. The database error text is not copied into the response.
- The same three-try bound ADR-007 already uses for success applies to failure writes.
- A generation that fails validation still moves the row off `RECEIVED` when the database accepts the write. Cover this on the in-memory repository and, after feature 2, on SQLite.
- A restart after feature 2 keeps the `FAILED` row.
- This feature does not change `client_id` derivation (that is a separate bug fix, PR #23 / SEC-02) and does not add AES associated data (SEC-07).

**Files likely touched.** `src/structured_output_gateway/application/orchestrator.py`, both repository classes, `tests/integration/test_orchestrator.py`, and the SQL integration test from feature 2.

**Effort.** M (S if feature 2 has already landed and you only fix the failure write).

**Dependencies.** The retry-and-surface behavior can land on `InMemoryGenerationRepository` alone. Durability across restart depends on feature 2. Server-generated audit ids and an HMAC fingerprint wait on D8; do not block the failure write on D8.

### 4. Hold an idempotency key while the first request is in flight

Source: review SEC-09.

**Why this teaches something.** Check-then-act is the concurrency bug a single `curl` never shows. Two overlapping requests with the same key both miss the cache, both call the provider, and both return 200 with no `X-Idempotent-Replay` header. You practice a unique constraint, an in-flight row inserted before the side effect, and the same rule on the in-memory store (a lock) so tests and production do not drift.

**Today.** `api/routes/generations.py` loads the record, runs generation, then `save_idempotency_record`. The in-memory map has no lock. The SQL table has no uniqueness on `(client_id, idempotency_key_hash)`, and `get_idempotency_record` uses `.first()`.

**Acceptance criteria** (match D5):

- The repository claims the key before `StructuredGenerationService.execute`. A second claim of the same `(client_id, idempotency_key_hash)` does not start a second provider call.
- The SQL model has a unique constraint on `(client_id, idempotency_key_hash)`, added as a new Alembic revision on top of feature 2. A duplicate insert fails.
- The in-memory repository enforces the same single-winner rule under `asyncio.gather`.
- Two concurrent posts, same key and same body, result in one provider call. One response is the original; the other is either a replay (`X-Idempotent-Replay: true`) or the conflict status D5 chooses. Neither response is a second successful generation.
- The same key with a different body still returns `IDEMPOTENCY_CONFLICT`, including when the first request is in flight.
- A crashed owner leaves a recoverable in-flight row (an expiry, so the key is not stuck forever). The test sets the expiry in the past and shows a new claim can proceed.
- Replay still decrypts with the existing encryptor. This feature does not change the encryption format.

**Files likely touched.** `src/structured_output_gateway/api/routes/generations.py`, `src/structured_output_gateway/ports/repository.py`, `src/structured_output_gateway/infrastructure/persistence/repository.py`, `src/structured_output_gateway/infrastructure/persistence/models.py`, a new Alembic revision, `tests/integration/test_api_routes.py`, the SQL integration test.

**Effort.** M.

**Dependencies.** Feature 2 for the unique constraint and the migration. The in-memory lock can be developed first. D5 chooses wait-versus-409. Do not widen this into SEC-02 (per-caller identity) or SEC-07 (ciphertext associated data).

### 5. Make the budget settings control the request

Source: review LR-05.

**Why this teaches something.** A name in `.env.example` is not behavior until some object reads it. You follow one knob from the environment, through `AppSettings`, into `RetryBudget`, and into a test that would fail if the orchestrator kept the dataclass default. That is the usual shape of "the config file lies."

**Today.** `RetryBudget()` uses 60 seconds, 2 validation repairs, 2 provider retries per transient error, and 5 total calls. Setting `REQUEST_DEADLINE_SECONDS=1` changes `AppSettings` and leaves the budget at 60. The three `MAX_*` keys are not fields.

**Acceptance criteria:**

- `AppSettings` grows `max_validation_repairs`, `max_provider_retries`, and `max_total_provider_calls`, populated from `MAX_VALIDATION_REPAIRS`, `MAX_PROVIDER_RETRIES`, and `MAX_TOTAL_PROVIDER_CALLS`. Defaults match ADR-004 (2, 2, and 5) and the current dataclass.
- The orchestrator builds `RetryBudget` from those three values plus `request_deadline_seconds`. `RetryBudget()` with no arguments may remain the unit-test default; the HTTP path must not use it.
- A test sets `MAX_VALIDATION_REPAIRS=0` (or constructs the service with that budget) and shows a schema failure stops after the initial attempt.
- A test sets a short `REQUEST_DEADLINE_SECONDS` and shows the budget's `deadline_seconds` is that value, not 60.
- `.env.example` keys stay, and the README mentions them only as caps the process reads.
- Provider retry execution stays in #15 (review C4). Deadline enforcement around the provider call stays in #16 (review C5). This feature does not add that behavior unless D10 expands it because those PRs will not merge.

**Files likely touched.** `src/structured_output_gateway/config.py`, `src/structured_output_gateway/application/orchestrator.py`, `src/structured_output_gateway/api/dependencies.py` if the service is built there, `.env.example`, `tests/unit/test_policies.py`, `tests/integration/test_orchestrator.py`.

**Effort.** S.

**Dependencies.** None. Reconcile with #11 (it already threads budgets through), #15, and #16 (D10).

### 6. Check the provider schema against an allowlist at startup

Source: review C9. This is a projection design, not a one-line crash fix. The application schema and the provider schema are different documents (ADR-003, ADR-014).

**Why this teaches something.** Structured-output APIs accept a subset of JSON Schema. Keywords you leave in the provider copy become runtime 400s, or they look like guarantees the provider never enforced. You practice a recursive walk, a startup failure, and the rule that dropping a keyword from the provider copy is safe only when the Pydantic model still enforces it.

**Today.** `SchemaProjector._clean_for_provider` removes `title` only. `CustomerProfileV1`'s provider schema still has `email.format == "email"`, an `anyOf` on optional `age`, and `default: null`. Invoice quantity is a string with no pattern. `lifespan` in `main.py` does not inspect the projected keywords. #11 strips `title`, `default`, `minLength`, and `maxLength` and does not fail startup on anything else.

**Acceptance criteria** (the forbidden set is D4; the bullets assume the suggested allowlist):

- One allowlist module lists keywords the provider copy may contain, and lists keywords that must be removed or rewritten (`format`, `pattern`, `minLength`, `maxLength`, `minimum`, `maximum`, `minItems`, `maxItems`, `default`, `title`).
- Startup walks every registered provider schema, including `$defs` and nested `items`. A forbidden keyword aborts process start with an error that names the schema and the keyword.
- Optional fields use the nullable form the allowlist allows, and `default` is absent.
- The public schema from `GET /v1/schemas/...` still exposes `format` and bounds. Tests show the provider copy and the public copy differ on purpose.
- A unit test projects all three shipped schemas and asserts the forbidden keys are absent at every depth.
- Adding `pattern` to currency or decimal fields changes what the API accepts. That change belongs with the strict-type bug fix, not with this feature, unless D4 explicitly includes it.

**Files likely touched.** `src/structured_output_gateway/domain/schema_projection.py`, `src/structured_output_gateway/main.py`, `docs/decisions/ADR-014-startup-provider-schema-projection.md` (record the allowlist), a new `tests/unit/test_schema_projection.py`.

**Effort.** M.

**Dependencies.** None. Reconcile with the keyword stripping in #11/#12 so you extend one projector. D4 must be decided first so the allowlist is the owner's list.

### 7. Pick one markdown-fence policy and lock it with a test

Source: review C6. The code, the comment, ADR-010, the README, and the unit test do not describe the same rule. That is a policy choice.

**Why this teaches something.** A parser that "helps" by stripping a fence will also accept a prefix plus one JSON object and return it as trusted output. You practice changing a test that currently freezes the leak, and you practice writing the rule in one place so the next reader does not have to guess.

**Today.** A leading `` ```json `` is removed. A closing fence is removed only when the string also ends with `` ``` ``. An unclosed fence still parses. `` ```JSON `` does not match and fails. `test_parse_markdown_wrapped_json` expects the closed form to succeed.

**Acceptance criteria** (match D3; suggested default is reject):

- The owner has written down the policy (D3) before the code changes.
- Under the suggested policy, `ResponseParser.parse` runs `json.loads` on the trimmed text and does not strip fences. A leading backtick raises `GatewayError` with `JSON_PARSE_ERROR`.
- `test_parse_markdown_wrapped_json` is updated in the same pull request so the suite matches the policy. An unclosed fence, a closed fence, and `` ```JSON `` all fail.
- Trailing prose after a JSON object still fails, as it does today.
- The README sentence about rejecting markdown wrappers stays true, or it is edited in the same pull request to match the policy the owner actually chose.
- ADR-010 is updated if the owner chooses anything other than "exactly one JSON object, no fence stripping."

**Files likely touched.** `src/structured_output_gateway/application/parser.py`, `tests/unit/test_parser.py`, `README.md` only if the sentence would become false, `docs/decisions/ADR-010-strict-parser-semantics.md` if the decision changes.

**Effort.** S.

**Dependencies.** D3. No code dependency. Feature 12 (streaming) should wait until this policy is settled. Feature 8 (golden set) should include whatever cases this policy locks.

### 8. Add a golden-set eval for validation quality

Source: not a review bug. The repository's job is validation quality, and today that quality is a pile of separate unit tests with no shared fixture format a new schema must extend.

**Why this teaches something.** A non-deterministic model still needs a deterministic check. A golden file (raw provider text in, expected trusted JSON or expected failure code out) teaches you to pin the parser, the Pydantic model, and the business validator together, and to notice when a "helpful" coercion changes a result. You also learn the difference between an eval of the validator and a live call to a model.

**Today.** Tests cover many cases one function at a time. There is no `tests/fixtures/` directory and no table a student can add a row to when they add a schema version.

**Acceptance criteria:**

- A directory of golden cases, one file or one row per case, each naming `schema_name`, `schema_version`, the raw provider text, and either the expected `data` object or the expected `FailureCode`.
- A pytest module loads every case and runs it through `ResponseParser`, the registered Pydantic model, and the registered business validator. No network, no API key.
- At least one success and one expected failure for each shipped schema (`customer_profile` v1, `invoice_extraction` v1, `support_ticket` v1).
- The invoice success case includes a total that matches the line items within the existing 0.01 tolerance. One invoice failure case is an arithmetic mismatch and expects `BUSINESS_VALIDATION_ERROR`.
- `CONTRIBUTING.md` says that a new schema version adds a golden case in the same pull request.
- The harness calls the same functions production uses. It does not reimplement parsing.
- Cases that depend on features 6 and 7 are added in those pull requests, or this feature lands after them so the goldens are not rewritten twice.

**Files likely touched.** `tests/evals/` (or `tests/fixtures/goldens/`), a small loader test, `CONTRIBUTING.md`. No change to production behavior.

**Effort.** M.

**Dependencies.** None to start a first set against today's parser. Best built after features 6 and 7 so the expected codes stay stable. Uses `MockProvider` only if you also drive the orchestrator; the validator-level harness does not need feature 1.

### 9. Allowlist the provider base URL and the model name

Source: review SEC-06.

**Why this teaches something.** The server holds the provider secret. The caller must not choose where that secret is sent. You practice rejecting URLs at startup (scheme, host, and address class) and turning off redirects so a 302 cannot leave the allowlist. You also separate "the model the client asked for" from "the model the server will pay for."

**Today.** `AppSettings` accepts `openai_base_url` values such as `http://169.254.169.254` and `file:///etc/passwd`. The adapter posts there with `Authorization: Bearer {openai_api_key}`. Any authenticated caller can set `model` to a string other than `default`, and the adapter forwards it.

**Acceptance criteria** (match D11 for the model half):

- Startup fails when `OPENAI_BASE_URL` is not `https`, when the host is not on `OPENAI_BASE_URL_ALLOWLIST`, or when the host resolves to loopback, link-local, or a private address. The default allowlist is `api.openai.com` only.
- The httpx client used by the adapter does not follow redirects.
- A unit test with `httpx.MockTransport` shows a disallowed base URL never produces a request. The test must not contact the network.
- The caller's `model` is used only when it is on a server allowlist (suggested default: `default` and `gpt-4o-mini`). Any other value fails the request with a client error before `generate` is called. The audit row may store the rejected alias; the outbound JSON may not.
- Production and development use the same URL check. The offline provider from feature 1 does not need an OpenAI URL when it is the selected provider.

**Files likely touched.** `src/structured_output_gateway/config.py`, `src/structured_output_gateway/infrastructure/providers/openai_adapter.py`, `src/structured_output_gateway/api/routes/generations.py` (model check), `.env.example`, new unit tests around the adapter and settings.

**Effort.** M.

**Dependencies.** Feature 1 is helpful so students can keep developing when the URL check rejects a placeholder key, and it is not required to land the check. D11 decides the model rule.

### 10. Protect docs and metrics outside local development

Source: review SEC-13.

**Why this teaches something.** Swagger and Prometheus are useful on a laptop and are extra surface in production. You practice turning framework defaults off by environment, and you practice a second credential so a metrics scraper does not hold a key that can call `/v1/generations`.

**Today.** Unauthenticated `GET /docs`, `GET /openapi.json`, and `GET /metrics/` return 200. `/v1/*` already returns 401 without a bearer token. The OpenAPI document does not contain the API keys.

**Acceptance criteria** (match D6):

- `APP_ENV=production`: `GET /docs`, `GET /redoc`, and `GET /openapi.json` return 404.
- `APP_ENV=development` (the student default): those three URLs stay available with no key, so the local tutorial still works.
- `APP_ENV=production`: `GET /metrics` without the metrics credential returns 401. With the credential it returns the Prometheus body.
- The metrics credential is a separate setting from `API_KEYS`. A generation key does not scrape metrics, and the metrics token does not call `/v1/generations`.
- `GET /health/live` and `GET /health/ready` stay unauthenticated in both environments.
- Tests cover both environments through `create_app()` or the settings object the factory reads.

**Files likely touched.** `src/structured_output_gateway/main.py`, `src/structured_output_gateway/config.py`, `.env.example`, `docker-compose.yml` (it already sets `APP_ENV=production`), `tests/integration/test_api_routes.py`.

**Effort.** S.

**Dependencies.** D6. No feature dependency. Registering the `structured_generation_*` collectors (review LR-11) is a separate bug fix; this feature only gates the endpoint that already exists.

### 11. Pin dependencies with a lockfile

Source: review SEC-14, and the local-run note in LR-07 that a fresh resolve floats.

**Why this teaches something.** `fastapi>=0.115.0` installs a different FastAPI on Tuesday than it did on Monday. Students then debug a settings parser or a signature that their classmate does not have. A lockfile teaches a repeatable install, the difference between a compatibility floor and a pin, and a CI job that audits the file you actually ship.

**Today.** There is no lockfile on `main`. CI runs `pip install -e ".[dev]"` and then a `pip-audit` invocation that does not reliably audit that resolve (review LR-10). The audited freeze on the day of the security review had no known vulnerabilities. PyYAML is installed and the application does not import it.

**Acceptance criteria** (match D7):

- A lockfile is committed. Suggested tool is `uv.lock`, because the README already uses uv. If #12 merges, keep that file and do not add a second format.
- A clean install from the lockfile, on Python 3.12, produces the same versions the lock records. Document the one command a student runs (`uv sync` or the equivalent you choose).
- CI installs from the lock. A pull request that edits `pyproject.toml` and does not update the lock fails CI.
- `pyproject.toml` keeps the existing minimum floors. The lock is the pin. Hashes are included if the chosen tool supports them without a custom installer the class cannot run.
- The student docs name the uv version you used, in one line, next to the install command.
- Fixing the `pip-audit --disable-pip` flag (LR-10) can ride along in this pull request because the audit has to point at the lock. Do not expand the pull request into the gitleaks work.

**Files likely touched.** `uv.lock` (or the lock the owner names), `.github/workflows/ci.yml`, `README.md`, `pyproject.toml` only if a floor must move to match the lock.

**Effort.** S.

**Dependencies.** None. If #12 has merged, the remaining work is CI-from-lock plus the one-line student instruction (D7, D12).

### 12. Optional: stream a generation without skipping validation

Source: not a review finding. Optional, and last.

**Why this teaches something.** Streaming is the feature students ask for, and it collides with ADR-010 (exactly one JSON object, no prose). You practice an explicit contract: which bytes are untrusted progress, and which event is the validated document. You also practice leaving the existing `POST /v1/generations` response unchanged so current clients keep working.

**Today.** `LLMProviderPort.generate` returns one `ProviderResponse`. The HTTP handler returns one JSON body after validation.

**Acceptance criteria** (only if D9 says this is in scope):

- A separate route (suggested: `POST /v1/generations:stream`) or a different `Accept` value. `POST /v1/generations` stays a single JSON body.
- The client receives a final event whose `data` is the canonical validated object, the same object the non-streaming route would return. The server does not emit that event before the parser, Pydantic model, and business validator have passed.
- Progress events, if any, are clearly marked untrusted and are not the same shape as the success body.
- The offline provider from feature 1 can produce the scripted stream in tests. The test does not call a live model.
- Fence policy from feature 7 applies to the assembled text. A streamed markdown fence is not trusted just because it arrived in pieces.
- Auth, payload size, idempotency, and the audit row match the non-streaming route. An idempotency replay returns the final validated body, not a second live stream of a new provider call.

**Files likely touched.** `src/structured_output_gateway/ports/provider.py`, `src/structured_output_gateway/infrastructure/providers/openai_adapter.py`, the offline provider, `src/structured_output_gateway/api/routes/generations.py`, `src/structured_output_gateway/application/orchestrator.py`, new tests.

**Effort.** L.

**Dependencies.** D3 and D9. Feature 1 for an offline test. Feature 4 if the stream honors idempotency, which it should. Do not start this while feature 7 is still undecided.

## Design decisions needing the owner

Implementers stop at these until the owner picks an option. Suggested defaults are recommendations, not decisions. Write the choice down in the feature PR (a short ADR addendum is enough).

### D1. What the offline provider is, and when it turns on

Feature 1. #11 and #12 add `PROVIDER_MODE` and a regex `DemoProvider` that extracts fields from the user's text.

Suggested default: `auto|offline|openai`, fixture replay through `LLMProviderPort`, no regex extraction. `production` refuses `offline` and `auto`. If #11 or #12 merges first, either adopt `DemoProvider` as the official offline implementation and change feature 1's acceptance criteria in writing, or replace the regex with fixtures. Do not leave both in the tree.

### D2. Alembic, or create-all at startup

Feature 2. #11 and #12 call `create_all`, ping the database, and remove the `alembic` dependency.

Suggested default: Alembic is the only schema creator. Startup does not call `create_all`. The no-Docker student URL is a SQLite file (`sqlite+aiosqlite:///./gateway.db`) so a restart demo works. `:memory:` stays for unit tests. Compose keeps Postgres. The migration command is one Makefile target. If #11 or #12 has merged, this feature becomes "replace `create_all` with the first revision", not a second creator beside it.

Readiness: unreachable database is HTTP 503. A repository that was not pinged does not report `"database": "connected"`. Keep #20's honest label if that PR has merged.

### D3. Markdown fences

Feature 7, and any golden case that includes a fence.

Suggested default: reject every fence. Trimmed text goes to `json.loads`. Update `test_parse_markdown_wrapped_json` in the same PR. This matches ADR-010 and review C6.

The other real option is to keep accepting one complete fenced object and to reject unclosed fences and trailing prose. That option needs an ADR-010 edit, because the ADR currently says no heuristic extraction. Coding starts after the owner picks one.

### D4. Provider-schema allowlist

Feature 6. #11 already drops `title`, `default`, `minLength`, and `maxLength`.

Suggested default: the provider copy may contain the structural keywords OpenAI strict mode accepts (`type`, `properties`, `required`, `additionalProperties`, `items`, `enum`, and `anyOf` only as a nullable pair). It must not contain `format`, `pattern`, `minLength`, `maxLength`, `minimum`, `maximum`, `minItems`, `maxItems`, `default`, or `title`. The public schema keeps formats and bounds. Startup fails when a forbidden key remains.

Do not add new `pattern` constraints that change validation inside this feature. That overlaps the strict-type bug fix (review C1).

### D5. In-flight idempotency: wait, or 409

Feature 4.

Suggested default: the loser waits up to 5 seconds for the row to leave `IN_FLIGHT`. If it is `SUCCEEDED`, return the replay. If it is still in flight, return 409 with the existing conflict style (a `GatewayError`, no second provider call). An in-flight row older than the idempotency TTL can be claimed again. Same rule on the memory store and on SQL.

### D6. How metrics authenticate

Feature 10.

Suggested default: production disables `/docs`, `/redoc`, and `/openapi.json`. Production `/metrics` requires `METRICS_TOKEN` as a bearer token, distinct from `API_KEYS`. Development leaves docs and metrics open. Health probes stay open in both.

A network policy instead of a token is acceptable if the owner writes it down and the tests encode the same rule (for example, metrics bound to a separate port). Pick one.

### D7. Lockfile tool

Feature 11. #12 adds `uv.lock` and does not switch CI to it.

Suggested default: `uv.lock`, CI installs from that lock, floors stay in `pyproject.toml`. If #12 merges, extend that lock into CI. Do not introduce `pip-tools` or a second lock.

### D8. Client request ids and the input fingerprint

Feature 3 can ship without this.

Suggested default, as a follow-up inside feature 3 only if you want it: keep echoing `X-Request-ID` for correlation, and store a server-generated id as the audit primary key so two clients cannot overwrite one row. HMAC the input fingerprint with a server secret so a stolen database does not confirm a guessed document. Skipping D8 is allowed. The failure-write retry is not optional.

### D9. Is streaming in scope?

Feature 12.

Suggested default: defer it. Leave the section in this plan so a later student can take it. Any implementation that does happen must not present unvalidated tokens as trusted `data`, and it waits until D3 is decided.

### D10. How far feature 5 goes

Feature 5.

Suggested default: pass the four numbers into `RetryBudget` and stop. Transient retries stay in #15. Enforcing the deadline around the in-flight provider call stays in #16. If those PRs are closed without merging, the owner can add that scope to feature 5 in writing. Do not absorb it silently.

### D11. Who picks the model?

Feature 9, together with the base-URL allowlist.

Suggested default: the outbound model is `default_model_alias` unless the caller sends `default` or a name on a short allowlist (`gpt-4o-mini` to start). Anything else is a client error before the provider call. The base URL allowlist and the redirect ban do not wait on this choice; the model rule does.

### D12. Reconciliation rule for #11 and #12

Features 1, 2, 5, 6, and 11.

Before opening a pull request for feature 1 or feature 2, re-read #11 and #12. If they are merged, attach a short gap list (acceptance criterion, still open or already done) to the new PR. If they are still open, link them and do not duplicate the same files for the same behavior. The owner would rather close this plan's item as "done by #12" than review two offline providers.

## Left out of this plan on purpose

Bug fixes from the same reviews belong to other pull requests. They are not features here: strict scalar types (C1), duplicate JSON keys (C2), decimal overflow and the stuck `RECEIVED` row on unexpected exceptions (C3, the audit half of which is feature 3 only for `complete_failure`), provider retries (C4, PR #15), deadline enforcement past reading the setting (C5, PR #16), non-finite exponents (C7), nesting limits (C8), `finish_reason=length` (C10), re-parsing `parsed_json` (C11), default secrets and comma-separated `API_KEYS` (SEC-01, LR-01), per-caller idempotency identity (SEC-02), blank bearer tokens and constant-time compare (SEC-03, SEC-04), prompt delimiters (SEC-05), encryption associated data (SEC-07), raw body size (SEC-10), log redaction (SEC-11), Compose hardening (SEC-12), README path case (LR-02), `make install` when `.venv` exists (LR-06), README claims the code does not implement (LR-08), relocating `Implementation.md` (LR-09), the CI audit fallback and gitleaks (LR-10, except the lockfile install in feature 11), and registering Prometheus collectors (LR-11).

## Working agreement for a feature pull request

- One feature per pull request.
- State which decision (D1–D12) you followed.
- Tests cover the acceptance criteria for that feature.
- `pytest`, `ruff check src tests`, `ruff format --check src tests`, and `mypy src tests` pass.
- Do not take drive-by refactors into unrelated modules.

None of these are implemented in this PR.
