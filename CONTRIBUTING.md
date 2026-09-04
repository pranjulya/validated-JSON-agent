# Contributing to Structured Output Gateway

Thank you for your interest in contributing! This project provides a production-grade gateway bridging probabilistic LLMs with deterministic software contracts.

## Development Workflow

1. **Prerequisites**: Python 3.12+ and [`uv`](https://github.com/astral-sh/uv).
2. **Environment Setup**:
   ```bash
   uv venv .venv --python 3.12
   source .venv/bin/activate
   uv pip install -e ".[dev]"
   ```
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

## Architectural Guidelines

- **Ports & Adapters (Hexagonal Architecture)**: Domain models and validators must never import FastAPI, SQLAlchemy, or provider SDKs.
- **Fail-Closed Persistence**: A success response must never be returned without a durable audit record.
- **Strict Separation of Retries**: Provider resilience retries (network timeouts/429s) must not increment validation repair counters.
- **Content-Free Observability**: Do not log raw user prompts, outputs, or authentication tokens.
