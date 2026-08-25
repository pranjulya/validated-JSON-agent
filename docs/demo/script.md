# Demo script (10–15 min, no live LLM key)

Default path uses local run or `docker compose` and fakes/recorded payloads — no `OPENAI_API_KEY`. Live smoke is an optional appendix (cap 3 calls).

## Setup (1m)

```bash
cp .env.example .env   # GATEWAY_API_KEYS set; provider/DB keys not required for the default demo
# compose option: set POSTGRES_PASSWORD
```

## 1) Health (1m)

```bash
uvicorn structured_output_gateway.main:app --reload --host 127.0.0.1 --port 8000 &
curl http://127.0.0.1:8000/health/live     # → { status: ok }
curl -s http://127.0.0.1:8000/health/ready | jq .   # 200 ok (or 503 not_ready/DB only if DB required — never probes the LLM)
```

## 2) Discovery (2m)

```bash
curl -s http://127.0.0.1:8000/v1/schemas -H "Authorization: Bearer $GATEWAY_API_KEYS" | jq .
# customer_profile, invoice_extraction, support_ticket each version "1", latest "1"
curl -s http://127.0.0.1:8000/v1/schemas/customer_profile/versions/1 \
  -H "Authorization: Bearer $GATEWAY_API_KEYS" | jq .description
```

Point: gateway owns schemas (§4); only `provider/model = "default"` accepted.

## 3) Generate: customer happy path (2m)

```bash
curl -X POST http://127.0.0.1:8000/v1/generations \
  -H "Authorization: Bearer $GATEWAY_API_KEYS" -H "Content-Type: application/json" \
  -d '{"schema_name":"customer_profile","schema_version":"1","input":"Jane Q. Public is 31 and her email is user@example.com","provider":"default","model":"default"}' | jq .
# 200 { request_id, schema_name, status: success, data: { name, email, age }, metadata: { logical_attempts:1, repaired:false } }
```

Trusted output is Pydantic-validated instance JSON — not raw provider text.

## 4) Repair: invoice arithmetic (fake, 2m)

With fake provider, send an invoice golden that first returns a `total` mismatch, then repairs (`INVOICE_TOTAL_MISMATCH`). Use `pytest -q -k repair` or a canned response. Highlight: deterministic business issues (Decimal `ROUND_HALF_UP`), max 2 repairs / 3 logical attempts, no-progress hash.

## 5) Error envelope (2m)

```bash
# 401 no auth
curl -X POST http://127.0.0.1:8000/v1/generations -H "Content-Type: application/json" \
  -d '{"schema_name":"customer_profile","schema_version":"1","input":"hi"}' | jq .
# 404 unknown schema — before any provider call
# 422 exhausted with details: [{ code, path }] (max 20), safe sanitized messages
```

## 6) Compose + smoke teaser (1m, if available)

```bash
docker compose up --build -d
./scripts/smoke_container.sh   # build + migrate + live + ready + GET /v1/schemas
docker compose down
```

## 7) Wrap (30s)

Limitations up front (V1): mechanical validators, per-process limits, no source-grounding, no payload on persist 503 (A-01/A-02/A-06), metrics/logs content-free ([`docs/operations/runbooks.md`](../operations/runbooks.md)).

## Appendix: live smoke (opt-in)

```bash
RUN_PROVIDER_SMOKE=1 OPENAI_API_KEY=sk-… pytest -m provider
```

Hard cap 3 live generations (one per schema, invariant checks only — not exact prose equality).
