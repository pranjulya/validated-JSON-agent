# API examples

All `/v1/*` require `Authorization: Bearer <api-key>` from `GATEWAY_API_KEYS`. Health is unauthenticated. Use synthetic inputs; no PII.

## Common headers

- `Authorization: Bearer …` — allowlist key.
- `Idempotency-Key: 1–128` safe chars — replay is AES-GCM encrypted, 24h TTL.
- `X-Correlation-ID` — echoed or replaced; always returned as `X-Request-ID`.

## Happy 200

```bash
curl -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer $GATEWAY_API_KEYS" \
  -H "Content-Type: application/json" \
  -d '{
    "schema_name": "customer_profile",
    "schema_version": "1",
    "input": "Jane Q. Public is 31 and her email is user@example.com",
    "provider": "default",
    "model": "default"
  }'
```

Success body `status: success`, `data` is canonical trusted JSON, `metadata: { logical_attempts, provider_calls, validation_retries, provider_retries, repaired }`.

Discovery:

```bash
curl -s http://127.0.0.1:8000/v1/schemas -H "Authorization: Bearer $GATEWAY_API_KEYS" | jq .
curl -s http://127.0.0.1:8000/v1/schemas/customer_profile/versions/1 \
  -H "Authorization: Bearer $GATEWAY_API_KEYS" | jq .
```

## 401 unauthenticated

Missing/wrong key:

```bash
curl -X POST http://127.0.0.1:8000/v1/generations \
  -H "Content-Type: application/json" \
  -d '{"schema_name":"customer_profile","schema_version":"1","input":"hi"}'
# → 401 { error: { code: AUTHENTICATION_FAILED } }
```

## 404 / 409 schema

Unknown schema:

```bash
curl -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer $GATEWAY_API_KEYS" -H "Content-Type: application/json" \
  -d '{"schema_name":"unknown","schema_version":"1","input":"hi"}'
# → 404 SCHEMA_NOT_FOUND (before any provider call)
```

Disabled version (if registered): `409 SCHEMA_VERSION_DISABLED`. Different `Idempotency-Key` body: `409 IDEMPOTENCY_CONFLICT` (`retryable: false`). Same key + same body replays the encrypted terminal response (same `request_id`).

## 413 / 429

- `input` empty-after-trim or `> 100 KiB` or JSON `extra` fields (`system`, `messages`, provider names other than `"default"`): `413 PAYLOAD_TOO_LARGE` or `422 REQUEST_VALIDATION_ERROR` (envelope `details: [{code, path}]`, max 20).
- Per-key limits (per process, A-06): `60/min` or `8` concurrent → `429 RATE_LIMITED_BY_GATEWAY` (`retryable: true`).

## 422 exhausted / validation

On parse/schema/business failure after 2 repairs (3 logical attempts, no-progress hash stops early):

```json
{ "error": { "code": "VALIDATION_RETRY_EXHAUSTED", "retryable": false, "details": [{ "code": "INVOICE_TOTAL_MISMATCH", "path": "total" }] } }
```

Non-repairable refusal/policy: `PROVIDER_REFUSAL` / `CONTENT_POLICY_ERROR` (no repair).

## 503 / 504 persist & provider

- DB unavailable before provider: fail closed, no provider call, `503` (A-02). After trusted result but `complete_success` still fails (3 retries): `503 PERSISTENCE_ERROR` with **no** `data` — the encrypted 503 is what replays for that idempotency key.
- Transient provider 429/5xx/timeout: retried with jitter; on exhaustion `503/504`.

## Health

```bash
curl http://127.0.0.1:8000/health/live   # → { status: ok }
curl http://127.0.0.1:8000/health/ready  # 200 when registry+DB ping ok; 503 { status: not_ready, reason: database }, never probes the LLM
```
