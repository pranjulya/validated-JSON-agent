from __future__ import annotations

import uuid

from fastapi import FastAPI, Request

from structured_output_gateway.api.auth import install_auth_error_handler
from structured_output_gateway.api.errors import install_error_handlers
from structured_output_gateway.api.limits import ConcurrencyLimiter, RateLimiter
from structured_output_gateway.api.routes.generations import router as generations_router
from structured_output_gateway.api.routes.health import router as health_router
from structured_output_gateway.api.routes.schemas import router as schemas_router
from structured_output_gateway.config import Settings, get_settings
from structured_output_gateway.domain.registry import build_default_registry


def create_app(
    settings: Settings | None = None,
    registry: object | None = None,
    generation_service: object | None = None,
) -> FastAPI:
    resolved = settings or get_settings()
    if not resolved.api_keys:
        msg = "GATEWAY_API_KEYS must not be empty"
        raise ValueError(msg)
    resolved_registry = registry if registry is not None else build_default_registry()
    docs_enabled = resolved.environment != "production"
    app = FastAPI(
        title=resolved.app_name,
        version="0.1.0",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = resolved
    app.state.registry = resolved_registry
    app.state.generation_service = generation_service
    app.state.rate_limiter = RateLimiter(per_minute=resolved.rate_limit_per_minute)
    app.state.concurrency_limiter = ConcurrencyLimiter(max_concurrency=resolved.max_concurrency)
    install_error_handlers(app)
    install_auth_error_handler(app)

    @app.middleware("http")
    async def _request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        if not getattr(request.state, "request_id", None):
            request.state.request_id = f"req_{uuid.uuid4().hex}"
        response = await call_next(request)
        rid = getattr(request.state, "request_id", "")
        if rid:
            response.headers.setdefault("X-Request-ID", rid)
        return response

    app.include_router(health_router)
    app.include_router(schemas_router)
    app.include_router(generations_router)
    return app


app = create_app()
