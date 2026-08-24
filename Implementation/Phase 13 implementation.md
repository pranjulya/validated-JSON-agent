# Phase 13 — Idempotency: Implementation Plan

> **Document role:** Executable Phase 13 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 11 (route) and Phase 12 (Postgres)**.  
> **Source of truth:** `Implementation.md` §22 Phase 13, §14.1 / §14.7, §15.4 / §15.5, §17.3–17.4, §18.3 idempotency rows, A-09, FR-020, ADR-008.  
> **Depends on:** Phase 11 POST `/v1/generations` (header ignored until this phase); Phase 12 `generation_requests` + client identity hash.  
> **Authorship:** Grok. Locked decisions in §3 implement **AES-GCM 24-hour replay** scoped by client + endpoint. This phase **does** add `IDEMPOTENCY_CONFLICT` — see D1 (SoT conflict with §12’s 23-code table).

For agentic workers: work this phase only. Do not add OTel, Redis, key rotation, or a diagnostic payload store. Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** If POST generate or Postgres audit tables are missing, **stop**. Do not encrypt payloads into `generation_requests`.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `Idempotency-Key` handling: request hash, PostgreSQL coalescing, AES-GCM encrypted terminal replay, 24-hour TTL, single env key.

**Learn:** exactly-once *illusion* vs idempotent effects. Two POSTs can share one generation; they never share another client’s data.

**Success criteria (all demonstrable):**

1. Same client + same key + same canonical body → **one** `StructuredGenerationService.generate` / provider spend; second response is the stored terminal JSON (status and body).
2. Same client + same key + **different** body → **409** `IDEMPOTENCY_CONFLICT`, `retryable: false`, no second generation.
3. Concurrent duplicates (two overlapping requests) coalesce on one `IN_PROGRESS` row; still one generation.
4. After TTL (24h default) the encrypted blob is gone; a new POST with the same key may generate again. Durable **audit** rows remain.
5. Cross-client reuse of the same key → **two** generations (scoped by `client_id`). Tests prove client A cannot decrypt/replay client B.
6. Missing or undersized `IDEMPOTENCY_ENCRYPTION_KEY` fails **startup** when generate is configured (A-09). Tests inject a 32-byte key.
7. Replay payload is AES-GCM; at rest it is not plaintext JSON. SELECT of `encrypted_response` does not contain `"schema_name"` / emails from the fixture.
8. Gates: `ruff` / `mypy` / `pytest` including postgres-marked coalescing tests.

---

## 2. In Scope / Out of Scope

**In scope**

- Alembic revision `idempotency_records` (§15.4).
- `IDEMPOTENCY_ENCRYPTION_KEY` (32 raw bytes, base64 in env).
- Canonical request hash; key format validation.
- Acquire / wait / replay / conflict API used by the generate route.
- AES-GCM seal/open with AAD binding client + hash.
- TTL delete of **ciphertext only** (`purge_expired_idempotency`).
- ADR-008 written under `docs/decisions/` (short, required because of D1).
- `FailureCode.IDEMPOTENCY_CONFLICT` + catalog row HTTP 409.

**Out of scope**

- Key rotation, dual-key decrypt → V1 non-goal / A-09.
- Redis.
- Prometheus (Phase 14 may add `idempotency_replays_total` later — **do not** add it here unless Telemetry.emit already has a hook; prefer Phase 14).
- Changing Phase 11 rate limits.
- Storing plaintext bodies in audit tables.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | **Add** `FailureCode.IDEMPOTENCY_CONFLICT` (layer `api`, domain `never`, HTTP **409**, envelope retryable **false**, message `"Idempotency key reused with a different request."`). §12 omitted it; §14.7 named it. Write **ADR-008** stating the taxonomy is extended by this already-specified public code. Do **not** add other codes. | Surface SoT conflict; do not stall §14.7. |
| D2 | Header optional. Absent → current Phase 11 behavior (new generation every time). Present → must match `^[A-Za-z0-9._-]{1,128}$` else **422** `REQUEST_VALIDATION_ERROR` (not 409). | §14.1 / §17.1 sanitize. |
| D3 | Scope unique `(client_id, endpoint, idempotency_key_hash)`. `endpoint` constant `POST /v1/generations`. `idempotency_key_hash = sha256(raw_key)`. Never store the raw header. | §14.7 / §15.4. |
| D4 | `request_hash = sha256(canonical_json)` of `{"schema_name","schema_version","input","provider","model"}` with **sorted keys**, UTF-8, stripped `input`, defaulted aliases. Extra HTTP fields do not exist (`extra=forbid`). | Stable hash. |
| D5 | States: `IN_PROGRESS` / `COMPLETED` / `FAILED`. Insert `IN_PROGRESS` **after** auth/validation **before** `service.generate`. On terminal HTTP mapping, update to COMPLETED (2xx) or FAILED (4xx/5xx from the service) and store ciphertext of the **exact JSON body** returned. | §15.4. |
| D6 | Conflict: existing row, `request_hash` differs → 409 immediately, no wait, no generate. | §14.7. |
| D7 | Coalesce: existing `IN_PROGRESS` + **same** hash → wait until `COMPLETED`/`FAILED` or request deadline. Poll interval **50 ms** via `Sleeper` (fake in tests). Do **not** start a second generate. If deadline hits while still IN_PROGRESS → `DEADLINE_EXCEEDED` 504 (do not steal the in-flight work). | §14.7 concurrent. |
| D8 | Replay: `COMPLETED`/`FAILED` + same hash + `expires_at > now` → decrypt and return stored status+body **without** generate. If ciphertext missing (TTL-deleted) → treat as **no record** and generate (new audit row). | TTL vs audit split. |
| D9 | AES-256-GCM. Key: env base64 → **exactly 32 bytes**. Nonce 12 random bytes. Storage: `nonce \|\| ciphertext \|\| tag` in `BYTEA`. AAD = `client_id \|\| 0x1f \|\| request_hash` UTF-8. Wrong AAD must fail open (raise `PersistenceFailed` / `INTERNAL_ERROR` — **do not** return another client’s body). | A-09 / §17.3. |
| D10 | `expires_at = created_at + 24h` (Settings `idempotency_ttl_seconds` default 86400, max 7d). Purge job/function NULLs `encrypted_response` where `expires_at <= now`. Does not delete the idempotency **row** until a longer retention (default 24h after expiry) — unique constraint must not block a legitimate reuse after TTL. **Lock:** after ciphertext expiry, **delete the whole idempotency row** so the unique key can be reused. Audit `generation_requests` stays. | §14.7 24h. |
| D11 | Startup: if generate routes are mounted, missing/short key → `create_app` raises. Tests pass a fixture key. | A-09. |
| D12 | Persist-fail-closed still wins: if `complete_success` fails, do **not** write a 200 ciphertext. Idempotency row → `FAILED` with encrypted 503 envelope **or** leave IN_PROGRESS to be reaped by TTL — **lock:** store FAILED + 503 `PERSISTENCE_ERROR` envelope so a retry with the same key does not spend the provider again **and** does not return trusted `data`. | A-02. |
| D13 | `cryptography` library for AES-GCM (stdlib has no GCM helper as ergonomic; justify the dep). | Standard choice. |
| D14 | Unique violation on insert of IN_PROGRESS: treat as concurrent coalesce (read the winner row). | Race. |
| D15 | Do not use request_id as the idempotency key. | Client-owned. |
| D16 | Metrics/logs: `idempotency_replay` / `conflict` events via existing `Telemetry.emit` if present; **no** raw key, **no** body. | Privacy. |

---

## 4. File-by-File Changes

### 4.1 New

| File | Contents |
|---|---|
| `migrations/versions/0002_idempotency_records.py` | Table + unique constraint. |
| `infrastructure/persistence/idempotency.py` | Acquire/replay/seal/open/purge. |
| `domain/crypto.py` **or** infrastructure `aesgcm.py` | Seal/open only. Keep crypto **out of domain** if it would import `cryptography` — put it in `infrastructure/persistence/crypto.py`. |
| `docs/decisions/ADR-008-idempotency-replay.md` | Taxonomy extension + AES-GCM + no rotation. |
| `tests/integration/test_idempotency.py` | Replay, conflict, concurrent, expiry, cross-client. |
| `tests/unit/test_idempotency_hash.py` | Canonical hash + header regex. |

### 4.2 Modified

| File | Change |
|---|---|
| `domain/failures.py` | `IDEMPOTENCY_CONFLICT` catalog row. |
| `api/routes/generations.py` | Honor header per D2–D8. |
| `api/errors.py` | 409 mapping. |
| `config.py` / `.env.example` | Key + TTL. |
| `main.py` | Fail startup on bad key. |
| `tests/unit/test_failures.py` | 24th code — update the “exactly 23” Phase 4 test to **24** with a comment pointing at ADR-008. |
| `AGENTS.md` | Phase 13 complete; next Phase 14. |

### 4.3 Do not create

Redis, key-rotation module, plaintext replay table.

---

## 5. Scenario Matrix

| Case | Generations | HTTP |
|---|---:|---|
| no header, two POSTs | 2 | 200, 200 (different request_ids) |
| same key, same body, sequential | 1 | 200, 200 identical body except... **lock: replay is byte-identical including original `request_id`** |
| same key, different `input` | 1 | 200 then 409 |
| two threads same key+body | 1 | both 200 (or one 200 one wait-then-200) |
| client B uses client A’s key+body | 2 | both 200 different request_ids |
| expired ciphertext, same key+body | 2 | 200, 200 new request_id |
| invalid header characters | 0 | 422 |
| persist-fail after success | 1 | 503 then same key replays **503** not 200-with-data |

Privacy: ciphertext bytes do not contain fixture email. Decrypt in unit test with the fixture key **only** inside the crypto unit test, not in logs.

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
AAD = f"{client_id}\x1f{request_hash}".encode()
nonce = os.urandom(12)
ciphertext = aesgcm.encrypt(nonce, plaintext, AAD)
blob = nonce + ciphertext  # tag appended by cryptography
```

---

## 7. Step-by-Step Implementation Order (TDD)

### Task 1: Pre-flight

- [ ] Phase 11 route + Phase 12 tables.
- [ ] Restate: one new failure code only, ADR-008.

### Task 2: Catalog + ADR-008 + header validation

- [ ] 409 message stable. 422 bad header. Green. Commit.

### Task 3: Canonical hash

- [ ] Field order / strip input. Green. Commit.

### Task 4: Crypto unit tests

- [ ] Round-trip; wrong AAD fails; plaintext not equal blob. Green. Commit.

### Task 5: Table + sequential replay/conflict

- [ ] Green. Commit.

### Task 6: Concurrent coalesce

- [ ] One generate. Green. Commit.

### Task 7: TTL purge + cross-client + persist-fail replay

- [ ] Green. Commit.

### Task 8: Startup key checks + gates

- [ ] `AGENTS.md` next Phase 14.

---

## 8. Verification Checklist

- [ ] One generation for sequential and concurrent duplicates.
- [ ] 409 on body mismatch; 422 on bad header.
- [ ] Cross-client isolation.
- [ ] Ciphertext not plaintext; TTL reuse allowed after purge.
- [ ] Persist-fail does not replay trusted `data`.
- [ ] Startup fails without 32-byte key.
- [ ] Failures catalog test updated (24 codes) + ADR-008.
- [ ] `ruff` / `mypy` / `pytest` fresh-green.

---

## 9. Learning Review (fill in at close-out)

| Question | Answer |
|---|---|
| Why encrypt replay if audit is metadata-only? | |
| Why scope by client_id? | |
| Why delete the row after TTL instead of keeping a dead unique key? | |
| Why is 409 not a provider retry? | |
| Simpler alternative rejected (store plaintext in Redis 24h)? | |

---

## 10. Risks / Watch-outs

- **Taxonomy drift.** Only one new code; do not sneak `CANCELLED`.
- **Wait forever.** Coalesce wait is deadline-bound.
- **Replay 200 after persist fail.** Forbidden.
- **AAD omitted.** Cross-client ciphertext swap.
- **Key in logs / tests stdout.**
- **Hash includes `request_id`.** Would make every call unique — don’t.

---

## 11. Explicitly Not Done When Phase 13 Ends

Not done because a header is parsed.

Not done if: two concurrent POSTs spend the provider twice; 409 leaks the other body; rotation exists; plaintext JSON sits in `encrypted_response`.

Stop at the phase boundary and request review. Next: **Phase 14 — Observability**.
