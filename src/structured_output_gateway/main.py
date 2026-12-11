"""FastAPI application factory and lifecycle management."""

import logging
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from prometheus_client import make_asgi_app

from structured_output_gateway import __version__
from structured_output_gateway.api.dependencies import (
    get_registry,
    get_settings,
    repository_is_overridden,
    set_repository,
)
from structured_output_gateway.api.errors import (
    gateway_error_handler,
    unhandled_exception_handler,
    validation_error_handler,
)
from structured_output_gateway.api.routes.generations import router as generations_router
from structured_output_gateway.api.routes.health import router as health_router
from structured_output_gateway.api.routes.schemas import router as schemas_router
from structured_output_gateway.domain.failures import GatewayError
from structured_output_gateway.infrastructure.observability.logging import (
    configure_structured_logging,
)
from structured_output_gateway.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
)

logger = logging.getLogger("structured_output_gateway")

# JSON keys and the other small fields around `input`. Kept far below the
# payload limit so an extra field cannot carry a second payload.
_REQUEST_BODY_ENVELOPE_ALLOWANCE_BYTES = 4_096


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and graceful shutdown lifecycle."""
    settings = get_settings()
    configure_structured_logging(level=settings.log_level)

    # Validate registry and provider schema projections at startup
    registry = get_registry()
    schemas = registry.list_callable_schemas()
    if not schemas:
        raise RuntimeError("Startup failed: No valid schemas loaded in registry.")

    sql_repo: SQLAlchemyGenerationRepository | None = None
    if not repository_is_overridden():
        sql_repo = SQLAlchemyGenerationRepository.from_url(settings.database_url)
        await sql_repo.initialize()
        set_repository(sql_repo)
        logger.info("Audit database ready")
    if settings.use_mock_provider:
        logger.warning(
            "No real OPENAI_API_KEY configured: using the offline rule-based DemoProvider "
            "(not an LLM). Set OPENAI_API_KEY to call a real model."
        )

    yield

    if sql_repo is not None:
        await sql_repo.dispose()


def create_app() -> FastAPI:
    """FastAPI application factory."""
    settings = get_settings()
    app = FastAPI(
        title="Structured Output Gateway",
        description="Enterprise gateway for schema-constrained LLM generation with multi-layer validation.",
        version=__version__,
        lifespan=lifespan,
        # Reject the raw body before Pydantic parses it. The route still
        # measures the decoded `input` field against max_payload_bytes.
        max_body_size=settings.max_payload_bytes + _REQUEST_BODY_ENVELOPE_ALLOWANCE_BYTES,
    )

    # Middleware: Request ID injection & correlation
    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Any]
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = req_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    # Exception Handlers
    app.add_exception_handler(GatewayError, gateway_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)

    # Routers
    app.include_router(health_router)
    app.include_router(schemas_router)
    app.include_router(generations_router)

    # Prometheus Metrics endpoint
    metrics_app = make_asgi_app()
    app.mount("/metrics", metrics_app)

    return app


app = create_app()


def run() -> None:
    """CLI runner."""
    settings = get_settings()
    uvicorn.run(
        "structured_output_gateway.main:app",
        host=settings.host,
        port=settings.port,
        reload=(settings.app_env == "development"),
    )


if __name__ == "__main__":
    run()
