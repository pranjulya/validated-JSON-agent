# Phase 16 — Production Packaging: Implementation Plan

> **Document role:** Executable Phase 16 plan. Product contracts still live in `Implementation.md`. If this file and `Implementation.md` conflict, stop and surface it — do not silently pick a side.  
> **Status:** Ready to implement **after Phase 12** for a real DB-backed `/health/ready`. Image/smoke can be sketched earlier but **ready must not probe the LLM** (A-11 / ADR-011).  
> **Source of truth:** `Implementation.md` §22 Phase 16, §6.2 pools, §8.1, §14.6, §20 Dockerfile/compose, FR-021, A-11.  
> **Depends on:** Phase 0 liveness; Phase 12 `GenerationRepository.ping()` (or equivalent SELECT 1).  
> **Authorship:** Grok. Locked decisions in §3 ship a **non-root** image, compose stack, migrations as a **separate** command, graceful shutdown, and `/health/ready`.

For agentic workers: work this phase only. Do not add 10 golden free-text evals (Phase 17) or rewrite README as the portfolio demo (Phase 18). Steps use checkbox (`- [ ]`) syntax.

**Hard gate.** `tests/unit/test_health.py` currently asserts `/health/ready` is **404**. This phase **replaces** that test. If `ping()` does not exist yet, implement a tiny engine `SELECT 1` here **or** stop and finish Phase 12 first — do **not** call OpenAI from ready.

---

## 1. Outcome and Measurable Success Criteria

**Build:** `Dockerfile` (non-root), `docker-compose.yml` (app + Postgres), `GET /health/ready`, graceful shutdown/drain, container smoke (build + migrate + live/ready + one discovery GET).

**Learn:** container lifecycle, connection draining, supply-chain basics (pin base image digest or tag + scan in CI if Phase 15 scan job exists).

**Success criteria (all demonstrable):**

1. Image runs as UID ≠ 0 (`USER` instruction). Process cannot write to `/app` source; writable dirs only `/tmp` (and nothing else required).
2. `GET /health/live` still 200 with no dependency checks.
3. `GET /health/ready` → 200 iff settings loaded, registry built (projection already failed at startup if bad), and **database** `ping()` succeeds when `DATABASE_URL` is configured. **Never** calls `LLMProvider`.
4. Provider down, DB up → ready **200**. DB down → ready **503** `{status: not_ready}` or catalog-free small JSON — **lock:** `{"status":"not_ready","reason":"database"}` **no** DSN, **no** exception text. Live still 200.
5. Production without `DATABASE_URL` → process **does not start** (Phase 12). Ready is not a substitute for that.
6. Compose: Postgres healthy, `alembic upgrade head` as an **init container/service**, then API. App command does **not** run migrations inline in the API worker (avoid multi-replica race).
7. SIGTERM: uvicorn/gunicorn wait for in-flight requests up to **≥ deadline** (lock **70s** drain > 60s request deadline). Test with a fake slow handler or documented `--timeout-graceful-shutdown`.
8. CI or `scripts/smoke_container.sh`: build, compose up, curl live+ready, curl `/v1/schemas` with test key, compose down. No live OpenAI key required (discovery only, or generate with a stub — **lock: smoke = live, ready, schemas list**).
9. Gates: existing pytest including the new ready tests; ruff/mypy.

---

## 2. In Scope / Out of Scope

**In scope**

- `Dockerfile`, `.dockerignore`, `docker-compose.yml`.
- `/health/ready` implementation; delete/replace `test_ready_is_absent`.
- Non-root user, pinned Python 3.12 slim (or distroless if smoke still works — prefer **slim** to keep alembic/psycopg simple).
- `CMD` uvicorn; documented `alembic upgrade head`.
- Graceful shutdown flags.
- Compose healthchecks.
- Smoke script.
- `.env.example` compose variables (`POSTGRES_PASSWORD` local-only).

**Out of scope**

- Kubernetes, Helm, multi-region.
- App executing `create_all`.
- Live provider in smoke.
- Golden eval set (Phase 17).
- Changing limiter semantics.

---

## 3. Locked Design Decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | `/health/ready` **unauthenticated** (FR-024: health stays open). | Load balancers. |
| D2 | Ready checks: (1) `app.state.settings` present, (2) `app.state.registry` present, (3) if a real Postgres repo is wired → `ping()`, else if `environment=production` → not ready (should not have started), else (local fake repo) ready **without** DB. | Laptop DX vs A-11. |
| D3 | Ready **must not** import/call the OpenAI client. Test: monkeypatch provider `generate` to raise; ready still 200 when DB ok. | A-11. |
| D4 | Dockerfile: `python:3.12-slim-bookworm`, `USER` after `pip install`, no `root` at runtime. Copy only `src`, `migrations`, `pyproject.toml`, lockfile. | Supply chain surface. |
| D5 | Install **runtime** extras (psycopg) in the image; skip dev/hypothesis. | |
| D6 | Listen `0.0.0.0:8000`. Document, do not commit host network. | |
| D7 | Migrations: compose service `migrate` depends_on postgres healthy, `restart: on-failure`, `entrypoint: alembic upgrade head`. API `depends_on: migrate completed`. | No auto-migrate in `create_app`. |
| D8 | Shutdown: `uvicorn ... --timeout-graceful-shutdown 70`. | 60s deadline + slack. |
| D9 | Postgres image `postgres:16-alpine`, volume, password from env. No public port required in prod compose overlay; local compose may publish `5432`. | |
| D10 | Image does not contain `.env` with real keys. Compose `env_file: .env` locally. | |
| D11 | `test_ready_is_absent` → `test_ready_ok` / `test_ready_db_down`. | Explicit 404 was a Phase 0/11 placeholder. |
| D12 | Trivy/image scan: optional CI job; do not block Phase 16 if registry auth is missing. Phase 15 may already scan Python deps. | Practical. |

---

## 4. File-by-File Changes

| File | Contents |
|---|---|
| `Dockerfile` | Slim, non-root, uvicorn CMD. |
| `.dockerignore` | `.venv`, tests caches, `.git`, `.env`. |
| `docker-compose.yml` | postgres, migrate, api. |
| `api/routes/health.py` | `GET /health/ready`. |
| `scripts/smoke_container.sh` | Build/up/curl/down. |
| `tests/unit/test_health.py` | Ready matrix. |
| `tests/integration/test_ready_postgres.py` | Marked postgres. |
| `.env.example` | Compose-oriented comments. |
| `AGENTS.md` | Next Phase 17. |

---

## 5. Scenario Matrix

| Case | live | ready |
|---|---|---|
| local fake repo, no DB | 200 | 200 |
| production missing URL | process does not start | — |
| postgres up, ping ok | 200 | 200 |
| postgres down | 200 | 503 `database` |
| OpenAI unreachable, DB up | 200 | **200** |
| SIGTERM during request | in-flight can finish ≤70s | |

Smoke: `GET /v1/schemas` 200 with `GATEWAY_API_KEYS` from compose env.

---

## 6. Illustrative shapes (not copy-paste-or-die)

```python
@router.get("/health/ready")
def ready(request: Request) -> JSONResponse:
    repo = getattr(request.app.state, "repository", None)
    if repo is not None and hasattr(repo, "ping"):
        try:
            repo.ping()
        except Exception:
            return JSONResponse({"status": "not_ready", "reason": "database"}, status_code=503)
    return {"status": "ok"}
```

Do not put `except Exception` in domain. Catch `PersistenceFailed` only.

---

## 7. Step-by-Step (TDD)

1. Pre-flight: live 200; ready currently 404.
2. Ready tests (fake ping fail/success, provider patched).
3. Implement ready; flip tests.
4. Dockerfile + dockerignore.
5. compose + migrate service.
6. Smoke script (manual or CI).
7. Graceful shutdown documented + flag.
8. Gates + `AGENTS.md`.

---

## 8. Verification Checklist

- [ ] Non-root image.
- [ ] Ready never calls LLM; DB down → 503; live 200.
- [ ] Migrations not in `create_app`.
- [ ] Compose boots empty DB via alembic.
- [ ] Smoke without OpenAI.
- [ ] `test_ready_is_absent` gone.
- [ ] `ruff` / `mypy` / `pytest`.

---

## 9. Learning Review (fill at close-out)

| Question | Answer |
|---|---|
| Why not probe the LLM on ready? | |
| Why migrate as a separate compose service? | |
| Why drain > 60s? | |
| Simpler alternative rejected (SQLite in the image)? | |

---

## 10. Risks / Watch-outs

- **A-11 violation.** Any OpenAI ping on ready fails the review.
- **DSN in 503 body.**
- **Root user** “so alembic works” — run migrate as the same non-root if possible.
- **Running pytest inside the production image** as the only smoke.

---

## 11. Explicitly Not Done When Phase 16 Ends

Not done because `docker build` succeeded.

Not done if: ready calls the provider; app runs as root; `create_all` on boot; smoke needs a paid API key.

Stop and request review. Next: **Phase 17 — Evaluation and Resilience Validation**.
