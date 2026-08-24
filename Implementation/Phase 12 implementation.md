# Phase 12 — Persistence and Migrations: Implementation Plan

> **Document role:** Executable Phase 12 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 8** (repository is called by the orchestrator). The schema/migrations can be built against the existing Phase 4 `GenerationRepository` port as soon as that port is present.  
> **Source of truth:** `Implementation.md` §22 Phase 12, §6.1 / §6.3 / §6.5, §8.5 items 3/9/10, §14.6 ready (probe only — HTTP route stays Phase 16), §15.1–15.3 / §15.5, §18.4, A-02 / A-11 / FR-017 / FR-018 / FR-025, ADR-006 / ADR-007.  
> **Depends on:** Phase 4 `GenerationRepository` + `PersistenceFailed` + `PERSISTENCE_ERROR`; Phase 8 service (for fail-closed wiring).  
> **Authorship:** Grok. Locked decisions in §3 keep this phase at **metadata-only PostgreSQL**. Idempotency table/AES-GCM is Phase 13. `/metrics` and OTel are Phase 14. Docker Compose as a product stack is Phase 16.

For agentic workers: work this phase only. Do not add `idempotency_records`, encryption of response bodies, Prometheus, or `/health/ready` HTTP if Phase 11 deferred that route to Phase 16 — **do** add `GenerationRepository.ping()`. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If `ports/repository.py` is missing, **stop**. Do not invent a second repository interface. If `StructuredGenerationService` is missing, still land migrations + adapter + integration tests; do not fake-generate inside the repository.

---

## 1. Outcome and Measurable Success Criteria

**Build:** PostgreSQL schema via **Alembic**, SQLAlchemy 2 models for `generation_requests`, `generation_attempts`, `validation_failures`, and a `PostgresGenerationRepository` that implements the existing port. `RECEIVED` before spend remains an orchestrator rule; this phase makes that write **durable**.

**Learn:** audit modeling, migrations, privacy-aware persistence. Success is metadata that can debug reliability **without** storing source text or trusted JSON.

**Success criteria (all demonstrable):**

1. `alembic upgrade head` from an empty database creates the three tables with FKs, check constraints, UTC timestamps, and unique `request_id`.
2. `record_request` inserts `status=RECEIVED`. Provider-call tests (orchestrator or a scripted service) prove **zero** inner provider calls if this insert raises `PersistenceFailed`.
3. `complete_success` after a trusted model: up to **3** write attempts; on final failure the HTTP/service outcome is `PERSISTENCE_ERROR` (503) and **no** trusted payload is returned (A-02). Persist retries do **not** increment provider or validation counters.
4. Columns never contain raw `input`, provider JSON, emails, authorization headers, or repair prompts. `input_fingerprint` is HMAC-SHA-256 hex, not the input.
5. Integration tests run against PostgreSQL (`@pytest.mark.postgres`). Default `pytest` without `DATABASE_URL` **skips** those tests (does not fail CI on a laptop with no Docker). CI job must set `DATABASE_URL` and run them.
6. Startup does **not** `create_all`. Production `environment=production` **requires** `DATABASE_URL`; empty URL fails `create_app`.
7. Domain package still does not import SQLAlchemy.
8. Gates: `ruff check src tests`, `ruff format --check src tests`, `mypy`, `pytest`.

---

## 2. In Scope / Out of Scope

**In scope**

- Runtime deps: `sqlalchemy>=2.0,<3`, `alembic`, `psycopg[binary]>=3` (justify in the PR: §20 / initial stack).
- `migrations/` Alembic env + one initial revision.
- `infrastructure/persistence/models.py` + `repository.py`.
- Additive fields on port dataclasses so §15 columns have a home (see D4).
- `GATEWAY_DATABASE_URL`, `GATEWAY_INPUT_HMAC_KEY` (32-byte secret, env).
- Bounded pool settings.
- `ping()` on the repository (SELECT 1).
- Retention **policy fields** + a pure `purge_expired(now)` function with tests. No cron daemon.
- Postgres integration tests; privacy grep-style assertions on stored rows.

**Out of scope**

- `idempotency_records`, AES-GCM, `IDEMPOTENCY_CONFLICT` → **Phase 13**.
- Structured logs / Prometheus / OTel → **Phase 14**.
- `GET /health/ready` HTTP → **Phase 16** (Phase 11 lock). `ping()` is enough here.
- Docker image / compose **product** stack → **Phase 16**. CI may use a Postgres service without shipping `docker-compose.yml` as the production artifact.
- Diagnostic raw-content store (needs its own ADR).
- Changing retry/call/deadline budgets.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | PostgreSQL 16-compatible SQL. SQLAlchemy 2 mapped style. Alembic revisions only. | §15.5 / §20. |
| D2 | Tables this phase: `generation_requests`, `generation_attempts`, `validation_failures`. **No** `idempotency_records`. | Phase 13. |
| D3 | PK `id` UUID (generated in app or `gen_random_uuid()`). Public `request_id` unique `TEXT` (`req_` + hex). | §15.1; keep IdFactory format. |
| D4 | **Additive** port fields (do not replace the Protocol). `RequestMetadata` gains `client_id`, `provider_alias`, `model_alias`, `input_fingerprint`. `AttemptMetadata` gains `attempt_kind`, `provider_request_id`, `finish_reason`, `failure_code`, `retry_disposition`, `started_at`, `completed_at`, `latency_ms`. `SuccessMetadata` / `FailureMetadata` gain token totals + latency if missing. New method `record_validation_issues(request_id, provider_call, issues)` **or** nest issues on `record_attempt` — pick **one**; prefer a dedicated method so attempts without issues stay narrow. | Port today is thinner than §15. Additive, not a new product. |
| D5 | `client_id` is an opaque identifier for the authenticated principal. **Do not** store the API key. Lock: `sha256(api_key_bytes).hexdigest()` unless a future allowlist supplies an explicit id. Column name stays `client_id` (value is already a hash). | §15.1 / §17.3. |
| D6 | `input_fingerprint = HMAC-SHA-256(key, utf-8 input).hexdigest()`. Key = `GATEWAY_INPUT_HMAC_KEY`, **32 raw bytes** after base64 decode. Missing/undersized key fails startup when a Postgres repo is configured. Do **not** reuse `IDEMPOTENCY_ENCRYPTION_KEY`. | Dictionary-attack resistance; key separation. |
| D7 | Status enum: `RECEIVED` / `SUCCEEDED` / `FAILED` / `REJECTED`. Check constraint. Allowed transitions: `RECEIVED→SUCCEEDED\|FAILED\|REJECTED` only. Illegal transition raises `PersistenceFailed`. | §8.6 / §15.5. |
| D8 | `attempt_kind` check: `INITIAL` / `VALIDATION_REPAIR` / `PROVIDER_RETRY`. `retry_disposition`: `NONE` / `PROVIDER_RETRY` / `VALIDATION_REPAIR` / `STOP`. `validation_failures.layer`: `PARSE` / `SCHEMA` / `BUSINESS`. | §15.2–15.3. |
| D9 | `validation_failures.safe_message` max 256 chars; `issue_code` and `field_path` only from already-sanitized `ValidationIssue` / `SchemaRepairIssue`. Never persist Pydantic `ctx` or input values. | FR-018. |
| D10 | `complete_success` / `complete_failure` retry **3** times at the **adapter** if the orchestrator does not already (Phase 8 D12: orchestrator retries, no sleep). **Lock:** keep retries in the **orchestrator** (already specified). The Postgres adapter raises `PersistenceFailed` on one failed commit. Do not double-retry (3×3). Adapter may retry **serialization/deadlock** once (SQLSTATE 40001/40P01) then raise — counts as the same orchestrator attempt. | Avoid 9 writes. |
| D11 | Short jitter for persist retries stays **orchestrator** (Phase 8 allowed zero sleep). If Phase 8 already retries immediately, Phase 12 does not add a second sleeper. Optional: orchestrator uses `Sleeper` with base 50 ms / cap 200 ms **only if** Phase 8 is being edited in the same PR to wire Postgres — do not silently change Phase 8 tests that pin zero sleep unless those tests inject a fake sleeper. | A-02 “short jitter” vs Phase 8 lock. Prefer fake-sleeper if jitter is added. |
| D12 | `DATABASE_URL` via `GATEWAY_DATABASE_URL`. Pool `pool_size=5`, `max_overflow=5`, `pool_timeout=5`. | §6.2 bounded pools. |
| D13 | `environment=production` ⇒ URL required and HMAC key required. `local`/`test` may inject a fake repository when URL is empty so discovery still boots. | Local DX vs fail-closed prod. |
| D14 | Retention: `Settings.request_retention_days` default **30**, `attempt_retention_days` default **30**. `purge_expired(now)` deletes attempts/issues older than the attempt window and requests in terminal state older than the request window. Does **not** delete `RECEIVED` rows younger than 24h (in-flight). No scheduler. | §15.5 “define retention”. |
| D15 | All datetimes timezone-aware UTC. | §15.5. |
| D16 | SQLAlchemy models live under `infrastructure/persistence/`. Domain does not import them. | §6.4 / §8.1. |
| D17 | Tests insert a fixture email/invoice in `input_fingerprint` source only; SELECT `*` from all three tables and assert the email string is absent. | Privacy. |
| D18 | `ping()` executes `SELECT 1`. Raises `PersistenceFailed` on operational error. | Ready later. |
| D19 | Do not log SQL bind parameters that could contain fingerprints in debug in production (`echo=False`). | §16.1. |
| D20 | Token totals: nullable; missing usage stays `NULL`, not `0`. | §15.1. |

---

## 4. File-by-File Changes

### 4.1 New

| File | Contents |
|---|---|
| `src/structured_output_gateway/infrastructure/persistence/models.py` | ORM tables. |
| `src/structured_output_gateway/infrastructure/persistence/repository.py` | `PostgresGenerationRepository`. |
| `src/structured_output_gateway/infrastructure/persistence/session.py` | Engine/session factory from URL. |
| `src/structured_output_gateway/infrastructure/persistence/purge.py` | `purge_expired`. |
| `migrations/env.py`, `migrations/versions/0001_audit_tables.py` | Initial revision. |
| `alembic.ini` | Script location `migrations`. |
| `tests/integration/test_postgres_repository.py` | Marked postgres. |
| `tests/integration/test_migrations.py` | Upgrade from empty. |
| `tests/integration/conftest.py` | Engine from `DATABASE_URL`. |

### 4.2 Modified

| File | Change |
|---|---|
| `pyproject.toml` | SQLAlchemy, Alembic, psycopg; pytest marker `postgres`. |
| `ports/repository.py` | Additive metadata fields + `ping` + issues method. |
| `config.py` / `.env.example` | URL, HMAC key, pool, retention. |
| `main.py` | Wire Postgres repo when URL set. |
| `application/structured_generation.py` | Use real repo when present; **do not** return payload if `complete_success` fails (already Phase 8). |
| `AGENTS.md` | When implementing: Phase 12 complete; next Phase 13. |

### 4.3 Do not create

Idempotency modules, `/metrics`, Docker Compose as the main deliverable, diagnostic payload tables.

---

## 5. Scenario Matrix

### 5.1 Migrations

| Case | Expected |
|---|---|
| empty DB `upgrade head` | three tables, FKs, checks |
| `upgrade` then `downgrade` (if downgrade is implemented) | optional; if you skip downgrade, document “upgrade-only V1” |
| second `upgrade head` | no-op |

### 5.2 Repository

| Call sequence | DB state |
|---|---|
| `record_request` | one RECEIVED row; fingerprint 64 hex chars |
| then `record_attempt` INITIAL | FK to request; tokens nullable OK |
| then `record_validation_issues` | layer/code/path; message ≤256 |
| then `complete_success` | status SUCCEEDED, `completed_at` set |
| `complete_success` on unknown id | `PersistenceFailed` |
| `RECEIVED→SUCCEEDED` twice | second `PersistenceFailed` (illegal transition) |

### 5.3 Fail-closed (service)

| Setup | Provider calls | Outcome |
|---|---:|---|
| DB down on `record_request` | 0 | `PERSISTENCE_ERROR` |
| success path; `complete_success` fails 3× | ≥1 | `PERSISTENCE_ERROR`, no `GenerationResult.data` to client |

### 5.4 Privacy

| Stored row | Forbidden substrings |
|---|---|
| any column | `@`, fixture email, raw invoice line descriptions from `input`, `Bearer ` |

Fingerprint **must** change when input changes; same input + same key → same fingerprint.

### 5.5 Purge

| Row age / status | Purged? |
|---|---|
| SUCCEEDED 31 days | yes (default 30) |
| RECEIVED 1 hour | no |
| issues whose attempt is purged | cascade |

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
class RequestStatus(enum.StrEnum):
    RECEIVED = "RECEIVED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


def input_fingerprint(key: bytes, source: str) -> str:
    return hmac.new(key, source.encode("utf-8"), hashlib.sha256).hexdigest()
```

---

## 7. Step-by-Step Implementation Order (TDD)

### Task 1: Pre-flight

- [ ] Port exists. Restate: no idempotency table, no OTel.

### Task 2: Alembic + models

- [ ] Failing migration test (needs DATABASE_URL).
- [ ] Initial revision. Green. Commit.

### Task 3: `record_request` / fingerprint

- [ ] Privacy test. Green. Commit.

### Task 4: attempts + issues

- [ ] FK + check constraints. Green. Commit.

### Task 5: complete_success / complete_failure / illegal transitions

- [ ] Green. Commit.

### Task 6: Wire orchestrator fail-closed (if Phase 8 present)

- [ ] DB down before spend. Persist fail after trust. Green. Commit.

### Task 7: ping + purge + pool settings

- [ ] Green. Commit.

### Task 8: Gates

- [ ] ruff / mypy / pytest (unit without postgres still pass).
- [ ] `AGENTS.md` next Phase 13.

---

## 8. Verification Checklist

- [ ] Migrations from empty Postgres.
- [ ] RECEIVED before any provider call when the service is wired.
- [ ] Success persist fail → 503 / `PERSISTENCE_ERROR`, no payload.
- [ ] No raw input in DB dumps of fixtures.
- [ ] HMAC fingerprint stable and keyed.
- [ ] Domain has no SQLAlchemy import.
- [ ] No `idempotency_records`.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why metadata-only? | |
| Why HMAC instead of SHA-256 of input? | |
| Why fail closed after a valid model? | |
| Why not `create_all` on startup? | |
| Simpler alternative rejected (SQLite file)? | |

---

## 10. Risks / Watch-outs

- **Phase 13 theft.** Encrypted response blobs do not belong here.
- **Double persist retry.** Orchestrator × adapter.
- **Fingerprint key = API key.** Forbidden.
- **SQLAlchemy in `domain/`.** Forbidden.
- **Logging bind params** of fingerprints in debug.
- **Laptop CI:** unmarked postgres tests must skip, not error.

---

## 11. Explicitly Not Done When Phase 12 Ends

Not done because a SQLite unittest passed.

Not done if: raw input is stored; `create_all` is the migration story; idempotency table exists; trusted JSON is returned without a SUCCEEDED row.

Stop at the phase boundary and request review. Next: **Phase 13 — Idempotency**.
