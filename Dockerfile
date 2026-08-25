FROM python:3.12-slim-bookworm AS base

WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN pip install --no-cache-dir . --extra psycopg 2>/dev/null || pip install --no-cache-dir . 2>&1 | tail -5; \
    pip install --no-cache-dir psycopg[binary]>=3.2 sqlalchemy>=2.0 2>/dev/null || true
RUN useradd -m appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "structured_output_gateway.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "70"]
