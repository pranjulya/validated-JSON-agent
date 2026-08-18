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
