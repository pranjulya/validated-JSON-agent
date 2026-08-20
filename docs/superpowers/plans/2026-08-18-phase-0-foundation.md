# Phase 0 — Foundation and Guardrails Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a runnable Python 3.12 FastAPI service skeleton with configuration, liveness, tests, lint/type checks, and CI — and nothing else.

**Architecture:** A `create_app()` factory builds a FastAPI app from `Settings`. The only HTTP route is `GET /health/live`. Domain, providers, PostgreSQL, schemas, auth, and readiness-with-dependencies are out of this plan.

**Tech Stack:** Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, uvicorn, pytest, httpx, ruff, mypy, GitHub Actions.

## Global Constraints

- Source of truth: root `Implementation.md`, including §1.1 V1 amendments.
- Work this phase only. Do not scaffold schemas, providers, SQLAlchemy, Alembic, OpenTelemetry, Docker, or generate endpoints.
- Package name: `structured_output_gateway` under `src/`.
- Python version floor: 3.12.
- Domain code (when it exists later) must not import FastAPI, provider SDKs, SQLAlchemy, or telemetry SDKs. Phase 0 has no domain package yet — do not invent one.
- Default request deadline is 60 seconds; configurable upper bound 120 seconds. Put the setting in config now; do not enforce it in middleware yet.
- Secrets never enter source control. `.env` is gitignored. `.env.example` has no real keys.
- Production must not expose interactive docs unless explicitly protected. Phase 0 hides `/docs` and `/redoc` when `environment=production`.
- Tests are deterministic. No live network, no provider SDK, no database.
- Initialize git in this repo if `.git` is missing. Commit after each task.

## File map

| Path | Responsibility |
|---|---|
| `.gitignore` | Ignore venvs, caches, `.env`, build artifacts. |
| `pyproject.toml` | Package metadata, runtime/dev deps, ruff/mypy/pytest config. |
| `src/structured_output_gateway/__init__.py` | Package version string. |
| `src/structured_output_gateway/config.py` | `Settings` and `get_settings()`. |
| `src/structured_output_gateway/main.py` | `create_app()` factory and ASGI `app`. |
| `src/structured_output_gateway/api/__init__.py` | API package marker. |
| `src/structured_output_gateway/api/routes/__init__.py` | Routes package marker. |
| `src/structured_output_gateway/api/routes/health.py` | `GET /health/live`. |
| `tests/conftest.py` | Shared FastAPI `TestClient` fixture. |
| `tests/unit/test_health.py` | Liveness contract. |
| `tests/unit/test_config.py` | Settings load and bounds. |
| `tests/unit/test_app.py` | Factory, production docs-off, no unexpected routes. |
| `.env.example` | Documented empty/safe defaults. |
| `README.md` | How to install, run, and test. |
| `AGENTS.md` | Pointer to `Implementation.md` and one-phase rule. |
| `.github/workflows/ci.yml` | ruff, mypy, pytest on Python 3.12. |

Do not create: `Dockerfile`, `docker-compose.yml`, `migrations/`, `domain/`, `ports/`, `infrastructure/`, generate/schema routes.

---

### Task 1: Git and ignore rules

**Files:**
- Create: `.gitignore`
- Modify: none (initialize `.git` if missing)

**Interfaces:**
- Consumes: nothing
- Produces: a git repository that will not commit `.env`, venvs, or caches

- [ ] **Step 1: Create `.gitignore`**

```gitignore
.venv/
venv/
__pycache__/
*.py[cod]
*.egg-info/
dist/
build/
.mypy_cache/
.ruff_cache/
.pytest_cache/
.coverage
htmlcov/
.env
.DS_Store
```

- [ ] **Step 2: Initialize git if needed**

```bash
test -d .git || git init
git add .gitignore Implementation.md docs/superpowers/plans/2026-08-18-phase-0-foundation.md
git status
```

Expected: `.gitignore` and existing docs are staged; `.env` is not present.

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "$(cat <<'EOF'
chore: add gitignore for Python tooling

Keep venvs, caches, and local env files out of version control.
EOF
)"
```

If `Implementation.md` and the plan are untracked, include them in this first commit or a immediately following `docs:` commit. Do not leave the repo with no initial commit.

---

### Task 2: Packaging and quality tools

**Files:**
- Create: `pyproject.toml`
- Create: `src/structured_output_gateway/__init__.py`
- Test: install the package in a venv and run tool help (no app tests yet)

**Interfaces:**
- Consumes: nothing
- Produces: installable package `structured_output_gateway` version `0.1.0`; extras `[dev]` with pytest, httpx, ruff, mypy

- [ ] **Step 1: Create the package marker**

```python
# src/structured_output_gateway/__init__.py
__version__ = "0.1.0"
```

- [ ] **Step 2: Write `pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "structured-output-gateway"
version = "0.1.0"
description = "Reusable gateway that returns schema-valid JSON or a controlled failure"
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.115,<1",
  "uvicorn[standard]>=0.32,<1",
  "pydantic>=2.9,<3",
  "pydantic-settings>=2.6,<3",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.3,<9",
  "httpx>=0.27,<1",
  "ruff>=0.8,<1",
  "mypy>=1.13,<2",
]

[tool.hatch.build.targets.wheel]
packages = ["src/structured_output_gateway"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]

[tool.ruff]
target-version = "py312"
line-length = 100
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.mypy]
python_version = "3.12"
strict = true
packages = ["structured_output_gateway"]
```

`README.md` is referenced by `pyproject.toml`. If it does not exist yet, create a one-line stub so the package metadata is valid:

```markdown
# Structured Output Gateway
```

- [ ] **Step 3: Create a venv and install**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Expected: install succeeds. `python -c "import structured_output_gateway; print(structured_output_gateway.__version__)"` prints `0.1.0`.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml src/structured_output_gateway/__init__.py README.md
git commit -m "$(cat <<'EOF'
chore: add Python 3.12 package and quality-tool config

Installable src layout with FastAPI runtime deps and ruff/mypy/pytest extras.
EOF
)"
```

---

### Task 3: Settings

**Files:**
- Create: `src/structured_output_gateway/config.py`
- Test: `tests/unit/test_config.py`

**Interfaces:**
- Consumes: environment variables and optional `.env`
- Produces:

```python
class Settings(BaseSettings):
    app_name: str = "structured-output-gateway"
    environment: str = "local"  # local | test | production
    log_level: str = "INFO"
    request_deadline_seconds: int  # default 60, ge=1, le=120

def get_settings() -> Settings: ...
def clear_settings_cache() -> None: ...
```

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_config.py
import pytest
from pydantic import ValidationError

from structured_output_gateway.config import Settings, clear_settings_cache, get_settings


def test_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "structured-output-gateway"
    assert settings.environment == "local"
    assert settings.log_level == "INFO"
    assert settings.request_deadline_seconds == 60


def test_deadline_upper_bound_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(request_deadline_seconds=121, _env_file=None)


def test_deadline_lower_bound_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(request_deadline_seconds=0, _env_file=None)


def test_get_settings_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_settings_cache()
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REQUEST_DEADLINE_SECONDS", "90")
    settings = get_settings()
    assert settings.environment == "production"
    assert settings.request_deadline_seconds == 90
    clear_settings_cache()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
source .venv/bin/activate
pytest tests/unit/test_config.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'structured_output_gateway.config'` (or import error for `Settings`).

- [ ] **Step 3: Write minimal implementation**

```python
# src/structured_output_gateway/config.py
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "structured-output-gateway"
    environment: str = "local"
    log_level: str = "INFO"
    request_deadline_seconds: int = Field(default=60, ge=1, le=120)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/unit/test_config.py -v
```

Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add src/structured_output_gateway/config.py tests/unit/test_config.py
git commit -m "$(cat <<'EOF'
feat: add typed application settings

Load env-backed Settings with a 60s default deadline and a 120s hard cap.
EOF
)"
```

---

### Task 4: App factory and liveness

**Files:**
- Create: `src/structured_output_gateway/main.py`
- Create: `src/structured_output_gateway/api/__init__.py`
- Create: `src/structured_output_gateway/api/routes/__init__.py`
- Create: `src/structured_output_gateway/api/routes/health.py`
- Create: `tests/conftest.py`
- Test: `tests/unit/test_health.py`
- Test: `tests/unit/test_app.py`

**Interfaces:**
- Consumes: `Settings`, `get_settings()`
- Produces:

```python
def create_app(settings: Settings | None = None) -> FastAPI: ...
app: FastAPI  # module-level ASGI target for uvicorn
```

`GET /health/live` returns HTTP 200 and body `{"status": "ok"}`.
No `/health/ready` in this phase.
No `/v1/*` routes in this phase.

- [ ] **Step 1: Write the failing tests**

```python
# tests/conftest.py
import pytest
from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test", _env_file=None)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
```

```python
# tests/unit/test_health.py
from fastapi.testclient import TestClient


def test_live_returns_ok(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_is_absent(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 404
```

```python
# tests/unit/test_app.py
from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


def test_create_app_uses_settings_title() -> None:
    app = create_app(Settings(app_name="gateway-test", environment="test", _env_file=None))
    assert app.title == "gateway-test"


def test_production_hides_docs() -> None:
    app = create_app(Settings(environment="production", _env_file=None))
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_non_production_exposes_docs() -> None:
    client = TestClient(create_app(Settings(environment="local", _env_file=None)))
    assert client.get("/openapi.json").status_code == 200


def test_no_generation_route_yet(client: TestClient) -> None:
    assert client.post("/v1/generations", json={}).status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/unit/test_health.py tests/unit/test_app.py -v
```

Expected: FAIL with `ModuleNotFoundError` for `structured_output_gateway.main` or missing `create_app`.

- [ ] **Step 3: Write minimal implementation**

```python
# src/structured_output_gateway/api/__init__.py
```

```python
# src/structured_output_gateway/api/routes/__init__.py
```

```python
# src/structured_output_gateway/api/routes/health.py
from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}
```

```python
# src/structured_output_gateway/main.py
from fastapi import FastAPI

from structured_output_gateway.api.routes.health import router as health_router
from structured_output_gateway.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    docs_enabled = resolved.environment != "production"
    app = FastAPI(
        title=resolved.app_name,
        version="0.1.0",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = resolved
    app.include_router(health_router)
    return app


app = create_app()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/unit/test_health.py tests/unit/test_app.py tests/unit/test_config.py -v
```

Expected: PASS.

- [ ] **Step 5: Typecheck and lint**

```bash
ruff check src tests
ruff format --check src tests
mypy
```

Expected: clean. Fix any issues in this task before committing.

- [ ] **Step 6: Manual smoke (optional but recommended)**

```bash
uvicorn structured_output_gateway.main:app --host 127.0.0.1 --port 8000
curl -sS http://127.0.0.1:8000/health/live
```

Expected: `{"status":"ok"}`. Stop the server.

- [ ] **Step 7: Commit**

```bash
git add src/structured_output_gateway/main.py \
  src/structured_output_gateway/api \
  tests/conftest.py tests/unit/test_health.py tests/unit/test_app.py
git commit -m "$(cat <<'EOF'
feat: add FastAPI factory and liveness endpoint

Expose GET /health/live and hide docs in production. No generate routes yet.
EOF
)"
```

---

### Task 5: Developer docs and env template

**Files:**
- Create: `.env.example`
- Modify: `README.md`
- Create: `AGENTS.md`

**Interfaces:**
- Consumes: settings field names from Task 3
- Produces: a new developer can install, run liveness, and run the quality suite from README alone

- [ ] **Step 1: Write `.env.example`**

```dotenv
APP_NAME=structured-output-gateway
ENVIRONMENT=local
LOG_LEVEL=INFO
REQUEST_DEADLINE_SECONDS=60

# Phase 0 has no provider, database, or API keys.
# Later phases will add:
# GATEWAY_API_KEYS=
# DATABASE_URL=
# OPENAI_API_KEY=
# IDEMPOTENCY_ENCRYPTION_KEY=
```

- [ ] **Step 2: Write `README.md`**

```markdown
# Structured Output Gateway

HTTP gateway that returns trusted, versioned, schema-valid JSON or a controlled failure. Design: [`Implementation.md`](Implementation.md).

Phase 0 is foundation only: the service starts and `GET /health/live` works. Generation, schemas, and providers are not implemented yet.

## Requirements

- Python 3.12+

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Run

```bash
uvicorn structured_output_gateway.main:app --reload --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/health/live
```

## Test and quality

```bash
pytest
ruff check src tests
ruff format --check src tests
mypy
```
```

- [ ] **Step 3: Write `AGENTS.md`**

```markdown
# Agent notes

- `Implementation.md` is the source of truth. Section 1.1 amendments override earlier sentences.
- Work one phase at a time. Do not scaffold future phases.
- Do not change retry limits, schema semantics, privacy behavior, or public contracts without an ADR.
- Current phase after this file is created: Phase 0 complete only when its verification checklist passes.
```

- [ ] **Step 4: Commit**

```bash
git add .env.example README.md AGENTS.md
git commit -m "$(cat <<'EOF'
docs: add README, agent notes, and env template

Describe Phase 0 setup without introducing secrets or future APIs as if they exist.
EOF
)"
```

---

### Task 6: CI

**Files:**
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `pyproject.toml` extras `[dev]`
- Produces: a workflow named `ci` that runs ruff, mypy, and pytest on Python 3.12

- [ ] **Step 1: Write the workflow**

```yaml
name: ci

on:
  push:
    branches: [main, master]
  pull_request:

jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install
        run: pip install -e ".[dev]"
      - name: Ruff
        run: |
          ruff check src tests
          ruff format --check src tests
      - name: Mypy
        run: mypy
      - name: Pytest
        run: pytest
```

- [ ] **Step 2: Run the same commands locally**

```bash
source .venv/bin/activate
ruff check src tests
ruff format --check src tests
mypy
pytest
```

Expected: all four commands exit 0. There is no provider import anywhere (`rg -n "openai|anthropic|sqlalchemy" src tests` is empty).

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "$(cat <<'EOF'
ci: run ruff, mypy, and pytest on Python 3.12

Keep the quality gate identical to the local Phase 0 verification commands.
EOF
)"
```

---

## Phase 0 verification checklist

Before calling this phase done, all of the following must be true from a fresh command run (not from memory):

- [ ] `pytest` passes
- [ ] `ruff check src tests` and `ruff format --check src tests` pass
- [ ] `mypy` passes
- [ ] `GET /health/live` returns `{"status":"ok"}`
- [ ] `GET /health/ready` is 404 (readiness is a later phase)
- [ ] `POST /v1/generations` is 404
- [ ] No provider SDK, SQLAlchemy, or OpenTelemetry dependency in `pyproject.toml`
- [ ] No raw secrets in the repo

## Out of scope (do not do in this plan)

- Pydantic domain schemas (`customer_profile`, invoice, ticket)
- Business validators and schema registry
- Provider adapter and repair loop
- PostgreSQL, Alembic, idempotency
- Authentication, rate limits, `/health/ready`
- Docker, OpenTelemetry, Prometheus

Those start at Phase 1+ under a separate plan.

## Spec coverage (this plan only)

| Spec item | Task |
|---|---|
| Phase 0 packaging / Python 3.12 | Task 2 |
| Configuration boundary | Task 3 |
| Application factory | Task 4 |
| Liveness | Task 4 |
| Lint / type / test tools | Tasks 2 and 4 |
| CI | Task 6 |
| Docs a new developer can follow | Task 5 |
| No provider code yet | All tasks |
| 60s deadline as config (not yet enforced) | Task 3 |
| Production docs hidden | Task 4 |

FR-001 through FR-025 generation/persistence requirements are intentionally not covered here.
