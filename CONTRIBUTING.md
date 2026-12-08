# Contributing to Structured Output Gateway

Thank you for your interest in contributing! This project provides a production-grade gateway bridging probabilistic LLMs with deterministic software contracts.

## Development Workflow

1. **Prerequisites**: Python 3.12 or newer (any CPython that matches `requires-python` in `pyproject.toml`) and [`uv`](https://docs.astral.sh/uv/) 0.13 or newer.
2. **Environment Setup**:
   ```bash
   uv venv .venv --python '>=3.12' --allow-existing
   . .venv/bin/activate
   uv pip install -e ".[dev]"
   ```
   `make install` runs the same commands. `--allow-existing` leaves an existing `.venv` in place, so the command is safe to run again. Activate with `.` so the line works in `sh` as well as bash.
3. **Running Checks**:
   ```bash
   # Run tests
   pytest

   # Run linter & formatter
   ruff check src tests
   ruff format src tests

   # Run strict type checking
   mypy src tests
   ```

## Local Docker Compose

`make docker-up` publishes the gateway on `127.0.0.1:8000` and Postgres on `127.0.0.1:5432`.

The database password is the `POSTGRES_PASSWORD` environment variable. When that variable is unset, Compose uses `postgres` so a laptop can start the stack without extra setup. That default is for local use. Set `POSTGRES_PASSWORD` in the project `.env` file (see `.env.example`) before using the stack for anything else. Compose puts the same value in the gateway `DATABASE_URL`, so change the variable rather than editing only one of the two settings. Use a URL-safe password.

## Architectural Guidelines

- **Ports & Adapters (Hexagonal Architecture)**: Domain models and validators must never import FastAPI, SQLAlchemy, or provider SDKs.
- **Fail-Closed Persistence**: A success response must never be returned without a durable audit record.
- **Strict Separation of Retries**: Provider resilience retries (network timeouts/429s) must not increment validation repair counters.
- **Content-Free Observability**: Do not log raw user prompts, outputs, or authentication tokens.
