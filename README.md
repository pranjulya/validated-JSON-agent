# Structured Output Gateway

HTTP gateway that returns trusted, versioned, schema-valid JSON or a controlled failure. Design: [`Implementation.md`](Implementation.md).

## Purpose

LLM text is probabilistic. Business apps need deterministic contracts. This service centralizes one reliability pattern — `request → constrain → parse → validate → classify → repair or fail → observe` — and exposes it over HTTP under `/v1`.

## What is trusted output

A 200 contains JSON serialized from a **validated Pydantic instance** plus schema/business checks at that exact `(schema_name, schema_version)`. No raw provider text is returned. Mechanical validators only — source-grounding/factual-presence checks are out of V1 (A-01). A failure returns a stable error envelope, not a stack trace.

## Requirements

- Python 3.12+, Postgres 16 (via compose), Docker for packaging.

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # set GATEWAY_API_KEYS; provider key not required for unit/contract tests
```

Env lives in [`.env.example`](.env.example). Production requires `GATEWAY_DATABASE_URL`, `GATEWAY_INPUT_HMAC_KEY` (32-byte base64), `IDEMPOTENCY_ENCRYPTION_KEY` (32-byte base64); placeholder/short API keys are rejected.

## Run locally

```bash
uvicorn structured_output_gateway.main:app --reload --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/health/live    # unauthenticated
curl http://127.0.0.1:8000/health/ready   # unauthenticated, pings DB when wired; never probes the LLM (A-11)
curl http://127.0.0.1:8000/metrics        # unauthenticated in non-production
```

Generate (auth required, `/v1/*`):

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

Schemas in V1: `customer_profile:v1`, `invoice_extraction:v1`, `support_ticket:v1`. See [docs/api/examples.md](docs/api/examples.md) for error examples (401/404/409/413/422/429/503). `provider` and `model` must be `"default"` (aliases only; raw model names rejected).

## Run with compose

```bash
# set POSTGRES_PASSWORD and keys in .env, then
docker compose up --build -d   # db waits healthy, migrate runs alembic upgrade head, api serves on :8000
./scripts/smoke_container.sh    # build + migrate + live + ready + GET /v1/schemas (no live LLM key)
docker compose down
```

Image: `python:3.12-slim`, non-root (`appuser`), `0.0.0.0:8000`, drain `70s` (covers the 60s deadline). Compose env from `.env`; never commit a `.env` with real keys.

## Auth

Static bearer allowlist (`GATEWAY_API_KEYS`, comma-separated). Default all callable schemas; `GATEWAY_SCHEMA_ALLOWLIST='{"<key>":["customer_profile:1"]}'` restricts per-key (403 `FORBIDDEN` on miss).

## Rate & concurrency limits (A-06)

Enforced **per process** (no Redis in V1): `60/min` and `8` concurrent per key (409? actually 429 `RATE_LIMITED_BY_GATEWAY`, `retryable: true`). N replicas means N× total. Documented at [`docs/operations/multi-instance-limits.md`](docs/operations/multi-instance-limits.md).

## Tests & quality

```bash
pytest                               # default: fakes + goldens, no network, no slow/provider
pytest -m provider  # opt-in: RUN_PROVIDER_SMOKE=1 + OPENAI_API_KEY, hard cap 3 live calls
RUN_SLOW=1 pytest -m slow tests/eval/test_load_fake.py  # load (marked slow)
ruff check src tests
ruff format --check src tests
mypy
```

## Observability

Content-free JSON logs (`_DENYLIST` drops raw input/output, `Authorization`, `Idempotency-Key`, emails); Prometheus at `/metrics` with §16.2 names; OTel spans via `OTEL_EXPORTER_OTLP_ENDPOINT` (exporter failure never fails a request). Alerts and dashboards: [`docs/operations/alerts.md`](docs/operations/alerts.md), [`docs/operations/dashboards.md`](docs/operations/dashboards.md).

## Limitations (V1)

- Mechanical validators only; invented-but-schema-valid fields are accepted (A-01).
- Persist fail-closed: on required DB failure callers get 503 with no trusted payload.
- Per-process limits; no shared quota (A-06).
- Single AES-GCM idempotency key; no rotation (A-09); no client-supplied schemas/prompts/temperature/credentials.

## Further docs

- Handoff: [`docs/handoff.md`](docs/handoff.md) — Backlog (post-V1): [`docs/v2-backlog.md`](docs/v2-backlog.md) — V1 non-goals / V2 — DoD: [`docs/v1-definition-of-done.md`](docs/v1-definition-of-done.md)
- API: [`docs/api/examples.md`](docs/api/examples.md) — ADRs: [`docs/decisions/README.md`](docs/decisions/README.md) — Operations: [`docs/operations/README.md`](docs/operations/README.md) — Demo: [`docs/demo/script.md`](docs/demo/script.md)
- Learning notes: [`Learning/`](Learning/README.md) — Interview Q&A: [`Learning/interview/questions-and-answers.md`](Learning/interview/questions-and-answers.md)
