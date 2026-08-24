# Phase 11 — Generation API: Implementation Plan

> **Document role:** Executable Phase 11 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 10 is complete** (Grok, 2026-08-24).  
> **Source of truth:** `Implementation.md` §22 Phase 11, §14.1–14.3, §6.2–6.3 / §6.5, §12 HTTP column, §17.1 auth/limits slice, A-05 / A-06 / A-07 / A-10, FR-003–004 / FR-015–016 / FR-022 / FR-024, §18.3 API tests (except idempotency).  
> **Depends on:** Phase 3 `/v1` auth + envelope helpers; Phase 4 catalog + `Failure`; Phase 8–10 `StructuredGenerationService` / `GenerationResult`.  
> **Authorship:** Grok. Locked decisions in §3 keep this phase a **thin HTTP adapter**: POST `/v1/generations`, per-process limits, stable envelopes (max 20 details). Idempotency is Phase 13. Real metrics exporters are Phase 14. Phase 15 hardens production key handling and **documents** the multi-instance limiter gap — it does not own the first limiter.

For agentic workers: work this phase only. Do not add AES-GCM replay, PostgreSQL, Prometheus, Docker, or extra IAM. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If `StructuredGenerationService.generate` is missing, **stop**. Do not call an SDK from the route.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `POST /v1/generations` — static API-key auth (already on `/v1/*`), request validation, per-process rate + concurrency limits, payload limit, 200 success body with metadata, stable error envelope with ≤20 `details`.

**Learn:** transport/domain separation. The route maps HTTP ↔ `GenerationCommand` / `GenerationOutcome`. It does not classify, retry, or validate business rules.

**Success criteria (all demonstrable):**

1. Authenticated happy path for all three schemas returns **200** matching §14.2 (`status=success`, canonical `data`, metadata counters). Header `X-Request-ID` equals body `request_id`.
2. Missing/invalid API key → **401** `AUTHENTICATION_FAILED` (same as discovery). `/health/live` still unauthenticated.
3. Every **reachable** §12 code from this route is covered by an API test: status, catalog `message`, `retryable`, optional `details`. Unreachable codes in V1 (`FORBIDDEN` without a per-client allowlist, `IDEMPOTENCY_CONFLICT`) are listed as out of scope, not invented.
4. `details` is omitted or a list of `{code, path}` only, length ≤ **20**. Never source text, prior output, provider bodies, SQL, or stack traces.
5. `input` empty-after-trim or missing required fields → **422** `REQUEST_VALIDATION_ERROR`. Extra request keys → 422. Unknown provider/model alias → 422.
6. `input` UTF-8 byte length > **100 KiB** (102400) or body over the envelope cap → **413** `PAYLOAD_TOO_LARGE`, **before** the orchestrator/provider.
7. Per-process rate and concurrency limits: exceeding either → **429** `RATE_LIMITED_BY_GATEWAY`, `retryable: true`. No Redis.
8. Disabled schema → **409** before provider; unknown → **404**; persist-fail-closed after valid model → **503** `PERSISTENCE_ERROR` with **no** `data` field.
9. OpenAPI includes POST `/v1/generations` (non-production docs). Contract tests pin success and error shapes. Production still disables `/docs` (existing Phase 0/3 behavior).
10. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- `api/routes/generations.py` + request/response Pydantic models (API layer only).
- Wire `create_app` to construct/inject `StructuredGenerationService` (fakes in tests).
- Map `GenerationResult` → 200; `Failure` → catalog HTTP + envelope + details.
- Per-process rate limiter + concurrency semaphore (A-06 / FR-022).
- Payload / body size gate (100 KiB input; slightly larger raw-body cap).
- `X-Correlation-ID` sanitize-or-replace (optional header; do not fail the request).
- OpenAPI + API contract tests for reachable terminal categories.
- Settings for rate, concurrency, payload, deadline (deadline already exists).

**Out of scope**

- `Idempotency-Key` replay, AES-GCM, coalescing → **Phase 13**. Do **not** read the header to pretend replay works. Duplicate POSTs generate twice. Do not add `IDEMPOTENCY_CONFLICT`.
- PostgreSQL repository implementation → **Phase 12**. Use the Phase 8 fake (or in-memory adapter) in process tests; the route still calls the repository **port** via the service.
- Prometheus / OTel exporters → **Phase 14**.
- Per-client schema allowlist / `FORBIDDEN` → default **all callable schemas**. Phase 15 may add allowlists.
- Production key-file hardening, SBOM, adversarial prompt suite beyond injection-as-data already in Phase 5/10 → **Phase 15**.
- `/health/ready` DB probe → **Phase 16** (A-11).
- Streaming, client-uploaded JSON Schema, raw model names, client-supplied temperature/retry/system prompts.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Route handler is **sync** (matches Phase 4/8 `generate`). `TestClient` as today. | Avoid an unplanned async rewrite. |
| D2 | Body model `GenerationRequest` (API): `schema_name: str`, `schema_version: str`, `input: str`, `provider: str = "default"`, `model: str = "default"`. `extra="forbid"`. No temperature, messages, schema, retry, credentials fields. | §14.2. |
| D3 | `input` must be non-empty after **trim**. Whitespace-only → 422 `REQUEST_VALIDATION_ERROR`. Do not trim-mutate the value passed to the command beyond what Phase 5 expects — **lock:** pass stripped `input` (spec: non-empty after trim). | §14.2. |
| D4 | V1 aliases: `provider` and `model` must be exactly `"default"` (case-sensitive). Anything else → 422 `REQUEST_VALIDATION_ERROR`, no provider call. Raw OpenAI model names rejected. | §14.2 / A-04. |
| D5 | `GenerationCommand` is built in the route (or a tiny `application` mapper). `request_id` from `request.state` (auth/error helpers already mint `req_` + hex). Pass it into the service so HTTP, logs, and result share one id. Extend `GenerationCommand` with `request_id: str` if Phase 4 omitted it — **additive**. | §14.1. |
| D6 | 200 body: `request_id`, `schema_name`, `schema_version`, `status: "success"`, `data`, `metadata` with the five Phase 8 fields. No `prompt`, `raw`, `usage` blob, model name internals, or stack. | §14.2. |
| D7 | Failure mapping: `status = failure.http_status`, envelope `code/message/retryable` from the catalog/`Failure`. Include `details` **only** when `failure.issues` is non-empty. Each detail: `code` (issue code string) and `path`. Cap 20, path-then-code. Never include `message` inside details (spec: code and path only). | §14.3 / A-10. |
| D8 | Exhausted codes: public message is the **exhausted** catalog string; `details` still reflect last issue codes/paths. `cause_code` is **not** a public envelope field (internal/audit only) unless already on Failure for persist. | §12 “RETRY_EXHAUSTED is not the root cause” for records, not for extra JSON keys. |
| D9 | Payload: `len(input.encode("utf-8")) > 102400` → 413 **after** JSON parse. Also reject if `Content-Length` present and `> 110 * 1024` (envelope slack) **before** reading body when cheap. If no Content-Length, rely on Starlette + input-field check; do not stream-unbounded — FastAPI loads JSON; tests cover the input-field 413. | §6.2. |
| D10 | Rate limit **per process, per API key**: default **60**/minute. Concurrency **per process, per API key**: default **8**. Settings: `rate_limit_per_minute: int = 60` (`ge=1`), `max_concurrency: int = 8` (`ge=1`). In-memory token bucket (or sliding window) + semaphore. No Redis (A-06). | FR-022; numbers were unspecified — lock defaults. |
| D11 | Both limiters return **429** `RATE_LIMITED_BY_GATEWAY`, `retryable: true`. No `Retry-After` required in V1 (catalog does not demand it). Optional `Retry-After: 1` is allowed if tests pin it — **lock: omit Retry-After** to keep the envelope the only contract. | §12. |
| D12 | Limiter key = the **presented** bearer token is wrong (secret in memory index). **Lock:** hash the key with `sha256` for the limiter map, or map to an opaque `client_id` if Phase 3 already has one. If keys have no client_id, use `sha256(token).hexdigest()` and **never** log it. | Privacy. |
| D13 | Concurrency slot acquired **after** auth + payload/schema request-shape validation, **before** `service.generate`. Released in `finally`. Rate token taken at the same point. 401/413/422 do **not** consume concurrency; **do** decide whether 401 consumes rate — **lock: unauthenticated requests use a separate coarse per-IP or global 60/min bucket** so brute-force keys cannot bypass. Simpler acceptable lock: **unauthenticated still counted on a `"unauthenticated"` bucket** (not IP) to avoid X-Forwarded-For spoof complexity in V1. | Least surprise. |
| D14 | `X-Correlation-ID`: if present, allow `^[A-Za-z0-9._-]{1,128}$`; else replace with the `request_id`. Echo a safe correlation on a response header `X-Correlation-ID` only if we accepted one — **lock:** echo sanitized or the request_id. Do not put it on the success JSON (not in §14.2). | §14.1. |
| D15 | `Idempotency-Key`: **ignore** (do not 400). Document in plan/OpenAPI description that it is not honored until Phase 13. Tests: two identical POSTs with the same key → **two** generations. | Phase boundary. |
| D16 | `create_app` grows explicit deps: `generation_service=` or a factory using registry + injected ports. Tests pass a service wrapping `FakeLLMProvider`. Default `create_app()` for local/dev: **must not** call a real provider if Phase 6 adapter is not configured. **Lock:** if no provider configured, `create_app` still starts (discovery works); POST generate returns **503** `INTERNAL_ERROR` or a typed “provider unconfigured” — **do not add a code**. Prefer: tests always inject a fake; production wiring is Phase 6+16. If Phase 6 adapter exists, wire it; if not, POST with default app uses an in-memory provider that always returns `PROVIDER_UNAVAILABLE` so the process still boots. Discovery remains usable. | Fail closed on spend without silent OpenAI. |
| D17 | Request validation errors from Pydantic/FastAPI must use the **catalog** envelope, not FastAPI’s default `{"detail": [...]}`. Install a handler for `RequestValidationError` → 422 `REQUEST_VALIDATION_ERROR`, `retryable: false`, **no** raw input in `details` (omit details or use field paths only, cap 20). | §14.3 vs FastAPI default. |
| D18 | `FORBIDDEN` not emitted. No per-client schema allowlist. | Default all callable. |
| D19 | Deadline: `Settings.request_deadline_seconds` (already 1..120, default 60) passed into the service budget. Client cannot set it. | A-07. |
| D20 | OpenAPI snapshot: `tests/golden/openapi.json` generated from `app.openapi()` for the generate path + error model, or focused contract tests without a brittle full dump. Prefer **path-focused** assertions plus an optional snapshot if the file stays reviewable. | §25.4. |
| D21 | No schema-specific branches in the route. | §6.4. |
| D22 | Docs/OpenAPI remain disabled when `environment=="production"` (already in `create_app`). | §17.1. |

### HTTP matrix (reachable from POST)

| Code | HTTP | retryable | details? |
|---|---:|---|---|
| `AUTHENTICATION_FAILED` | 401 | no | no |
| `REQUEST_VALIDATION_ERROR` | 422 | no | optional field paths only |
| `PAYLOAD_TOO_LARGE` | 413 | no | no |
| `RATE_LIMITED_BY_GATEWAY` | 429 | **yes** | no |
| `SCHEMA_NOT_FOUND` | 404 | no | no |
| `SCHEMA_VERSION_DISABLED` | 409 | no | no |
| `PROVIDER_AUTH_ERROR` | 502 | no | no |
| `PROVIDER_BAD_REQUEST` | 502 | no | no |
| `PROVIDER_RATE_LIMIT` | 503 | yes | no |
| `PROVIDER_TIMEOUT` | 504 | yes | no |
| `PROVIDER_UNAVAILABLE` | 503 | yes | no |
| `PROVIDER_REFUSAL` | 422 | no | no |
| `CONTENT_POLICY_ERROR` | 422 | no | no |
| `JSON_PARSE_ERROR` | 422 after exhaustion | no | parse path if any |
| `SCHEMA_VALIDATION_ERROR` | 422 after exhaustion | no | issue paths |
| `BUSINESS_VALIDATION_ERROR` | 422 after exhaustion | no | issue codes/paths |
| `VALIDATION_RETRY_EXHAUSTED` | 422 | no | last issues |
| `PROVIDER_RETRY_EXHAUSTED` | 503/504 (cause timeout → 504) | no | no |
| `DEADLINE_EXCEEDED` | 504 | no | no |
| `PERSISTENCE_ERROR` | 503 | no | no |
| `INTERNAL_ERROR` | 500 | no | no |

Unreachable here: `FORBIDDEN`. `IDEMPOTENCY_CONFLICT` not in §12 / not this phase.

Note: first-attempt parse/schema/business failures that **were** repaired internally never reach the client. The client sees 200 or a **terminal** code. API tests script the fake so the service returns the terminal `Failure` they assert.

---

## 4. File-by-File Changes

### 4.1 New source

| File | Contents |
|---|---|
| `src/structured_output_gateway/api/routes/generations.py` | POST handler, body models, mapping. |
| `src/structured_output_gateway/api/limits.py` | In-process rate + concurrency limiter. |
| `src/structured_output_gateway/api/schemas.py` (or `api/dto.py`) | Request/response models if not colocated on the route module. Prefer **one** `api/routes/generations.py` if still small. |

### 4.2 Modified

| File | Change |
|---|---|
| `main.py` | Include generate router; inject service + limiter into `app.state`. |
| `config.py` | `rate_limit_per_minute`, `max_concurrency`, `max_input_bytes=102400`. |
| `api/errors.py` | `RequestValidationError` handler; `Failure` → envelope + details helper (used by the route). Catalog messages if Phase 4 wired them. |
| `application/commands.py` | Additive `request_id`. |
| `.env.example` | Document new settings (no real keys). |
| `tests/unit/test_domain_imports.py` | API may import FastAPI; domain/application/ports still must not. |
| `AGENTS.md` | When implementing: Phase 11 complete; next Phase 12. |

### 4.3 Tests

| File | Contents |
|---|---|
| `tests/unit/test_generations_api.py` | Auth, 200 three schemas, validation 422, 413, 429, 404/409, mapped provider/repair terminals via injected service/fake. |
| `tests/unit/test_limits.py` | Rate and concurrency in-process. |
| `tests/unit/test_error_envelope.py` | details cap 20; no PII; RequestValidationError shape. |
| `tests/unit/test_schemas_api.py` | Unchanged 401/200 discovery. |
| Optional `tests/golden/openapi_generations.json` | Path snippet snapshot. |

### 4.4 Do not create

Alembic, `idempotency` modules, Redis, JWT, `FORBIDDEN` allowlist config, Docker.

---

## 5. Scenario Matrix

Use `TestClient` + injected fake provider/service. Auth header `Bearer k` from existing conftest.

### 5.1 Success (§19 first row)

| Body schema | Expected |
|---|---|
| customer_profile / 1 / valid source (fake returns valid JSON) | 200, metadata `(1,1,0,0,false)` unless fake scripts repair |
| invoice_extraction / 1 | 200, money **strings** |
| support_ticket / 1 | 200, enums |

Assert no `error` key; `X-Request-ID` == `request_id`.

### 5.2 Client / registry

| Case | HTTP | code |
|---|---:|---|
| no Authorization | 401 | `AUTHENTICATION_FAILED` |
| bad key | 401 | `AUTHENTICATION_FAILED` |
| missing `input` | 422 | `REQUEST_VALIDATION_ERROR` |
| `input`: `"   "` | 422 | `REQUEST_VALIDATION_ERROR` |
| extra body field `system` | 422 | `REQUEST_VALIDATION_ERROR` |
| `provider`: `"openai"` | 422 | `REQUEST_VALIDATION_ERROR` |
| `model`: `"gpt-4o"` | 422 | `REQUEST_VALIDATION_ERROR` |
| unknown schema | 404 | `SCHEMA_NOT_FOUND` |
| disabled version (injected registry) | 409 | `SCHEMA_VERSION_DISABLED` |
| `input` 102401 UTF-8 bytes | 413 | `PAYLOAD_TOO_LARGE` |
| 102400 bytes valid | not 413 due to size (may 422/200 depending on fake) | — |

Provider calls = 0 for all 4xx in this table except none should call.

### 5.3 Limits

| Case | Expected |
|---|---|
| 61st request in the same minute (fake clock or burst settings `rate_limit_per_minute=2`) | 429 `RATE_LIMITED_BY_GATEWAY` |
| concurrency=1, two overlapping requests (async/thread or a blocking fake) | second 429 |
| 401 flood | unauthenticated bucket; still 401 not 200 |

### 5.4 Terminal mapping (script service or provider)

One API test per reachable code in the HTTP matrix. For output failures, script **exhausted** or non-repairable terminals so the client sees them (do not assert 422 `JSON_PARSE_ERROR` if the orchestrator repairs and succeeds — that is a 200).

Minimum explicit rows:

| Scripted outcome | HTTP | code | details |
|---|---:|---|---|
| refusal | 422 | `PROVIDER_REFUSAL` | absent |
| timeout exhausted | 504 | `PROVIDER_RETRY_EXHAUSTED` | absent |
| deadline | 504 | `DEADLINE_EXCEEDED` | absent |
| validation exhausted with invoice issues | 422 | `VALIDATION_RETRY_EXHAUSTED` | `INVOICE_*` paths, ≤20 |
| persist fail after success | 503 | `PERSISTENCE_ERROR` | no `data` |
| inner `RuntimeError("timeout")` | 500 | `INTERNAL_ERROR` | message catalog; body must not contain `"timeout"` if that was `str(exc)` — public message constant only |

### 5.5 Privacy

| Check | Expected |
|---|---|
| 422/413/401 bodies | no `input` echo |
| FastAPI validation handler | no raw email in JSON |
| logs if any | no bearer token |

### 5.6 Regression

| Call | Expected |
|---|---|
| GET `/v1/schemas` | Phase 3 contract |
| GET `/health/live` | 200 no auth |
| POST `/v1/generations` without route file | — N/A after this phase; the route **exists** |

### 5.7 Idempotency header (negative)

Same key twice → two `request_id`s, two fake provider calls.

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_name: str
    schema_version: str
    input: str
    provider: str = "default"
    model: str = "default"


@router.post("/generations")
def create_generation(body: GenerationRequest, request: Request) -> JSONResponse:
    ...
```

200:

```json
{
  "request_id": "req_…",
  "schema_name": "customer_profile",
  "schema_version": "1",
  "status": "success",
  "data": {},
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

## 7. Step-by-Step Implementation Order (TDD)

Commit after each green task. **Do not start if Phase 10 is incomplete.**

### Task 1: Pre-flight

- [ ] Phase 8–10 tests green.
- [ ] Restate: no idempotency, no Redis, no new failure codes.

### Task 2: Request DTO + 422 handler

- [ ] Extra fields, missing input, whitespace input, aliases.
- [ ] Catalog envelope, not FastAPI `detail`.
- [ ] Green. Commit.

### Task 3: 200 happy path (one schema)

- [ ] Inject fake service/provider.
- [ ] `X-Request-ID` matches.
- [ ] Green. Commit.

### Task 4: Three schemas + metadata

- [ ] Parametrize.
- [ ] Green. Commit.

### Task 5: 401 / 404 / 409 / 413

- [ ] Zero provider calls.
- [ ] Green. Commit.

### Task 6: Failure mapping table

- [ ] Reachable §5.4 rows including details cap and persist-fail (no data).
- [ ] Green. Commit.

### Task 7: Rate + concurrency

- [ ] Settings=low in tests; 429 retryable true.
- [ ] Green. Commit.

### Task 8: OpenAPI + privacy + idempotency-ignored

- [ ] OpenAPI has POST `/v1/generations`.
- [ ] Duplicate Idempotency-Key → two calls.
- [ ] Green. Commit.

### Task 9: Gates + close-out

- [ ] `ruff` / `mypy` / `pytest`
- [ ] Fill learning table.
- [ ] `AGENTS.md`: Phase 11 complete; next Phase 12 Persistence.

---

## 8. Verification Checklist

- [ ] POST generate 200 for three schemas; canonical `data`.
- [ ] Auth 401; health 200 without auth.
- [ ] 422 extra fields / empty input / non-default aliases.
- [ ] 413 over 100 KiB; provider not called.
- [ ] 429 rate and concurrency; per-process only.
- [ ] 404/409 before provider.
- [ ] Envelope `details` ≤20, `code`+`path` only.
- [ ] Exhausted validation 422 with last issues; persist fail 503 without payload.
- [ ] `INTERNAL_ERROR` does not leak `str(exc)`.
- [ ] FastAPI default `detail` not used on this route.
- [ ] Idempotency-Key ignored (two generations).
- [ ] OpenAPI includes the path (non-production).
- [ ] Domain/application still FastAPI-free.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why is the route not allowed to call `RetryPolicy`? | |
| Why are rate limits per process, not Redis? | |
| Why ignore `Idempotency-Key` instead of half-implementing it? | |
| Why cap `details` at 20 and drop messages from details? | |
| Simpler alternative rejected (return provider JSON on 200)? | |
| What must Phase 13 add before clients can safely retry POSTs? | |

---

## 10. Risks / Watch-outs

- **Phase 13 theft.** Do not store replay bodies.
- **Phase 12 theft.** Do not add SQLAlchemy models to ship the route; keep the fake repository.
- **FastAPI `detail` leak.** One missed handler undoes the envelope contract.
- **Limiter keyed by raw API key.** Hash it.
- **413 after provider spend.** Size checks must precede `service.generate`.
- **`FORBIDDEN` / extra codes.** Do not invent them.
- **Rate-limit defaults too tight for tests.** Inject Settings; do not sleep 60s.
- **OpenAPI in production.** Keep docs off when `environment=="production"`.

---

## 11. Explicitly Not Done When Phase 11 Ends

Not done because curl returned JSON once.

Not done if:

- unauthenticated POST generate succeeds;
- extra request fields are accepted;
- `details` contain source text or more than 20 items;
- trusted `data` is returned on persist failure;
- Redis/idempotency/SQLAlchemy appeared;
- a client-supplied temperature or model name reached the provider.

Stop at the phase boundary and request review. Next: **Phase 12 — Persistence and Migrations**.
