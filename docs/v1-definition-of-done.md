# V1 Definition of Done — Phase 19 sign-off

Commit: `dd5c467` (Phase 18 merge). `Implementation.md` §23/§2.3 source of truth. Code was not changed to make this matrix green.

- **Status:** `met` (evidence exists), `partial` (shipped, residual), `gap` (owns phase named), `n/a` (V1 non-goal).
- **Fresh gates (this run):** `pytest -q` → **583 passed, 13 skipped** (no `--run-slow`/`--run-provider`). `mypy` → **Success: no issues in 59 source files**. `ruff check` → **All checks passed**. `ruff format --check` → **107 files already formatted**. Greps: grounded forbidden codes only in `domain/validation.py` allowlist constant (+ test) — genuine validators do not emit them. No `create_all` / `create_all.*create_app` in `src`. `GET /health/ready` never probes the LLM (checks only `generation_repository.ping()` and `database_url` in production).
- **Checklist:** every §23 bullet has a row; gaps name the owning phase; no contract/privacy leftovers.

## Product (§23 + §2.3)

| Bullet (§23/§2.3) | Status | Evidence (pytest node or file) |
|---|---|---|
| Discover all 3 V1 schemas via same endpoint | met | `tests/unit/test_discovery.py`, `tests/integration/test_schemas_discovery.py`, `GET /v1/schemas` + `/v1/schemas/{name}/versions/{v}` |
| Successful responses = canonical Pydantic data (trusted JSON) | met | `tests/unit/test_pipeline.py`, `tests/unit/test_orchestrator.py`, `tests/unit/schemas/*`, validated instance → `canonical_json()` |
| Every controlled failure → stable §14.3 envelope (`code`+`details {code,path}` ≤20, `retryable`) | met | `tests/unit/test_failures.py`, `tests/integration/test_generations_api.py::*envelope*`, `src/structured_output_gateway/api/errors.py` |
| Validation and provider retries are observably separate (FR-013/§13, different counters/metrics) | met | `tests/unit/test_resilience.py` vs `tests/unit/test_structured_generation_repair.py`, `§16.2` metrics |

## Correctness

| Bullet | Status | Evidence |
|---|---|---|
| Schema, business, registry, parser, classifier, retry tests cover boundaries | met | `tests/unit/validators/*`, `test_validator_boundaries.py`, `test_registry.py`, `test_parser.py`, `test_failures.py`, `test_retry_policy.py`, `test_resilience.py`, `test_structured_generation_repair.py` |
| Invoice arithmetic uses Decimal, `ROUND_HALF_UP` (Phase 2) | met | `src/structured_output_gateway/domain/validators/invoice_extraction_v1.py`, validator decimals tests, `resilience-evidence.md` |
| Source-grounding issue codes not implemented (A-01/ADR-013) | met | grep: only `CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE` / `URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE` in `domain/validation.py` deny-list + boundary test; `test_validator_no_pii.py` |
| Max 3 logical / 5 calls / 3 persist retries / 60s (cap 120s); 8 KiB cap, 20 details | met | `src/structured_output_gateway/domain/policies.py`, `tests/unit/test_retry_policy.py::test_retry_budget_defaults_match_plan`, repair + resilience tests |
| Old schema behavior protected (snapshots/immutability) | met | `tests/unit/test_public_schema_snapshots.py`, registry `extra=forbid` + version `"1"` tests |

## Production readiness

| Bullet | Status | Evidence |
|---|---|---|
| Auth + authorization + per-process rate (60/min) + concurrency (8) + payload (100 KiB) + 60s + cancellation + AES-GCM idempotency + graceful shutdown 70s | met | `tests/integration/test_generations_api.py` (401/403/413/429), `src/structured_output_gateway/api/limits.py`, `src/structured_output_gateway/api/auth.py`, `src/structured_output_gateway/infrastructure/persistence/crypto.py`, `Dockerfile`/`docker-compose.yml` `--timeout-graceful-shutdown 70` |
| Migrations apply to empty Postgres | met | `migrations/`, `tests/eval/test_migrations_empty.py` (or `alembic current`/`upgrade head`); no `create_all` in `create_app` (grep 0) |
| Required audit durable, fail-closed (RECEIVED before spend; no trusted data without success row) | met | `src/structured_output_gateway/application/structured_generation.py`, `tests/unit/test_structured_generation_coalesce.py`, `tests/eval/test_faults.py::test_db_down_*` |
| Logs/traces contain **no** test PII or raw payloads (FR-018) | met | `src/structured_output_gateway/infrastructure/observability/logging.py` (`_DENYLIST`, `test_log_keys.py`), `tests/eval/test_migrations_empty.py`, `test_validator_no_pii.py` |
| Dashboards distinguish first_attempt / repaired / provider_exhausted / terminal (§16.2) | partial | `docs/operations/alerts.md`, `docs/operations/dashboards.md`, `docs/operations/resilience-evidence.md` — PromQL placeholders per §16.4 (to tune with SLOs) |
| Security, deps, secrets, container scans (CI) | met | `.github/workflows/ci.yml`: `pip-audit --desc`, `gitleaks` / fallback grep `"sk-live-\|BEGIN PRIVATE KEY"`, `ruff`/`mypy`, SBOM if enabled |

## Delivery

| Bullet | Status | Evidence |
|---|---|---|
| Unit, integration, contract, golden, migration, container smoke in CI | met | pytest 583 pass; `tests/unit/**/*`, `tests/integration/*`, `tests/eval/test_migrations_empty.py`, `tests/golden/sources/{customer_profile,invoice_extraction,support_ticket}/` 10×3, `scripts/smoke_container.sh`, `docker-compose.yml` |
| Real-provider tests opt-in, bounded, tagged | met | `pytest.mark.provider`, `tests/eval/test_provider_smoke.py::test_provider_smoke_happy_paths` (muted, `RUN_PROVIDER_SMOKE=1` + `OPENAI_API_KEY`, cap **3**) |
| README + API examples + ADRs + runbooks + learning + Q&A | met | `README.md`, `docs/api/examples.md`, `docs/decisions/README.md` (+ `ADR-008`, `ADR-015`), `docs/operations/{runbooks,alerts,dashboards,multi-instance-limits,resilience-evidence}.md`, `Learning/{README,learning-path,concepts/{trust-chain,retry-domains},scenarios/first-generation,interview/questions-and-answers}.md`, `docs/demo/script.md` |
| Learner can explain trust chain, retry separation, versioning, privacy, trade-offs | partial | `Learning/...` per §21 (explanations by test, not by LLM description); relies on the docs above — verify by asking the Q&A without reading `src` |

## Not Done (V1 section of §23 — not invented here)

Happy-path JSON alone, one Pydantic example, or “provider advertises structured output” is **not** Done.

## Sign-off

| Field | Value |
|---|---|
| SHA | `dd5c467` (evidence run head) |
| Date | ________ (human fills at merge) |
| Signer | ________ |
| Next | Phase 20 — backlog & handoff (docs only, no `src/`) |

*Do not expand this PR with Docker/Redis/goldens to turn gaps green — those are their owning phases.*
