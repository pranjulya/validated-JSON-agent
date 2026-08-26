# Handoff

**V1 is frozen** (`docs/v1-definition-of-done.md` + `docs/v1-signoff.md`). No `src/` product code in this phase.

## How to run

- `README.md` (Setup/Run/Run-with-compose). Env: `.env.example`.
- Production env: `GATEWAY_DATABASE_URL`, `GATEWAY_INPUT_HMAC_KEY` (32-byte base64), `IDEMPOTENCY_ENCRYPTION_KEY` (32-byte base64), `GATEWAY_API_KEYS` (16+ chars, no placeholder). See `src/structured_output_gateway/config.py` + `src/structured_output_gateway/main.py`.
- Compose: `POSTGRES_PASSWORD` then `docker compose up --build -d` (db healthy → `alembic upgrade head` → api on `:8000 --timeout-graceful-shutdown 70`).

## Tests & markers

- Default: `pytest` (fakes + golden 10×3 sources; no network): `pytest -q` → 583 passed / 13 skipped (Phase 19 evidence).
- Slow: `pytest -m slow` (load) gated by `RUN_SLOW`. Provider: `pytest -m provider` needs `RUN_PROVIDER_SMOKE=1` + `OPENAI_API_KEY`, **cap 3** live calls (`tests/eval/test_provider_smoke.py`, docs `tests/eval/MARKERS.md`). Postgres: `pytest -m postgres` needs `DATABASE_URL`. Quality: `ruff check` + `ruff format --check` + `mypy`.

## Secrets & ops

- `GATEWAY_API_KEYS` (allowlist), `GATEWAY_INPUT_HMAC_KEY`, `IDEMPOTENCY_ENCRYPTION_KEY`. Never in `.env` committed; no `sk-live-` / `BEGIN PRIVATE KEY` in repo. CI: `pip-audit --desc`, secret scan, `ruff`/`mypy` (`.github/workflows/ci.yml`).
- `/health/live` always 200; `/health/ready` unauthenticated — registry + DB ping only, never probes the LLM (A-11). `/metrics` production-gated by `GATEWAY_METRICS_TOKEN`. Logs: content-free JSON (`_DENYLIST` drops `Authorization`, `Idempotency-Key`, emails); `OTEL_EXPORTER_OTLP_ENDPOINT` optional; exporter failure never fails a request (Phase 14).

## Who may merge schema versions

`Implementation.md` §4.4/§9.3/§25: released schema versions are **immutable**. Bumping a field/type/constraint requires a new numeric version (ADR if cross-cutting), fresh `public JSON Schema` snapshot, and `SchemaRegistry` entry — no in-place edits to `customer_profile:v1` (etc.). `latest_version` = highest numeric among non-disabled (A-08).

## What not to build without a new `Implementation.md` section + ADR

- Redis shared limiter / JWT / key rotation / source-grounding validators / streaming / multi-provider fallback / `/v2`. See `docs/v2-backlog.md`.

## Pointers

- Backlog: `docs/v2-backlog.md`. DoD: `docs/v1-definition-of-done.md`. Decisions: `docs/decisions/README.md`.
