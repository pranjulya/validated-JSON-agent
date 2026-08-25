FROM python:3.12-slim-bookworm AS base

WORKDIR /app
COPY pyproject.toml alembic.ini README.md ./
COPY migrations ./migrations
COPY src ./src
RUN pip install --no-cache-dir .
RUN useradd -m appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "structured_output_gateway.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "70"]
