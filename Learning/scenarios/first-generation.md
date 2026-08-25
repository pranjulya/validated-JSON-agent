# Scenario: your first generation

Run with `TestClient` (no DB, no LLM key) or live server — same contracts, same envelope.

## 1) Discover

```python
from fastapi.testclient import TestClient
from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app

client = TestClient(create_app(Settings(environment="test", api_keys=("k",), _env_file=None)))
client.get("/v1/schemas", headers={"Authorization": "Bearer k"}).json()
# → { schemas: [{ name: "customer_profile", versions: ["1"], latest_version: "1", lifecycles: {"1":"active"}}, ...] }
client.get("/v1/schemas/customer_profile/versions/1", headers={"Authorization": "Bearer k"}).json()
# → { title, lifecycle, body: <public JSON Schema> }   (no provider projection or prompt internals)
```

`ps aux | grep uvicorn` trick: disabled versions are `409 SCHEMA_VERSION_DISABLED` before any provider call.

## 2) Happy generate

```python
resp = client.post("/v1/generations",
    headers={"Authorization": "Bearer k"},
    json={"schema_name":"customer_profile","schema_version":"1","input":"Jane Q. Public is 31 and her email is user@example.com","provider":"default","model":"default"})
resp.json()
# { request_id, schema_name, schema_version, status: "success",
#   data: { name, email, age }, metadata: { logical_attempts:1, provider_calls:1, validation_retries:0, provider_retries:0, repaired:false } }
assert resp.headers["X-Request-ID"] == resp.json()["request_id"]
```

`data` came from `CustomerProfileV1` instance → `canonical_json()`, not from raw provider bytes.

## 3) Exhausted (fake a business mismatch)

Post the same shape with an `invoice_extraction` golden whose fake payload returns `total` off by `0.02` twice. After two repairs the response is `422 VALIDATION_RETRY_EXHAUSTED` with `details: [{ code: INVOICE_TOTAL_MISMATCH, path: total }]`. Same input with identical output also stops on no-progress SHA without consuming the third attempt.

## 4) Closed gates

- Omit auth → `401 AUTHENTICATION_FAILED`.
- `input: "   "` or `provider: "openai"` or extra `temperature` → `422 REQUEST_VALIDATION_ERROR`.
- `input` oversized → `413 PAYLOAD_TOO_LARGE`.
- Same `Idempotency-Key` + different `input` → `409 IDEMPOTENCY_CONFLICT`; same key+same body replays encrypted 200 (same `request_id`) for 24h.

## What to check next

- `pytest -q` (fakes): `tests/eval/test_golden_sources.py` runs 10 goldens per schema through the invariant validators.
- Failure table: `docs/operations/runbooks.md` — `PERSISTENCE_ERROR` never carries `data`; provider incidents are 503/504, quality spikes are 422.
