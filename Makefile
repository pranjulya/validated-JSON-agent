.PHONY: help install dev test lint format typecheck clean demo docker-build docker-up

# Toolchain: uv 0.13 or newer, and any CPython that satisfies
# requires-python in pyproject.toml (>=3.12). --allow-existing keeps an
# existing .venv; do not pass --clear, which would wipe a student's packages.
# Recipes use `. .venv/bin/activate` because `source` is not in POSIX sh.

help:
	@echo "Available commands:"
	@echo "  make install     - Create .venv if needed and install dependencies with uv"
	@echo "  make dev         - Run development server with reload"
	@echo "  make test        - Run test suite with pytest and coverage"
	@echo "  make lint        - Run Ruff lint checks"
	@echo "  make format      - Run Ruff format"
	@echo "  make typecheck   - Run Mypy strict type checking"
	@echo "  make demo        - Run interactive terminal demonstration"
	@echo "  make docker-up   - Run full stack using Docker Compose"

install:
	uv venv .venv --python '>=3.12' --allow-existing
	. .venv/bin/activate && uv pip install -e ".[dev]"

dev:
	. .venv/bin/activate && uvicorn structured_output_gateway.main:app --reload --host 127.0.0.1 --port 8000

test:
	. .venv/bin/activate && pytest --cov=structured_output_gateway tests/

lint:
	. .venv/bin/activate && ruff check src tests

format:
	. .venv/bin/activate && ruff format src tests

typecheck:
	. .venv/bin/activate && mypy src tests

demo:
	. .venv/bin/activate && python demo.py

docker-build:
	docker build -t structured-output-gateway:latest .

docker-up:
	docker compose up --build -d

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage dist build *.egg-info
	find . -type d -name "__pycache__" -exec rm -rf {} +
