from __future__ import annotations

from fastapi import FastAPI

from structured_output_gateway.api.auth import install_auth_error_handler
from structured_output_gateway.api.errors import install_error_handlers
from structured_output_gateway.api.routes.health import router as health_router
from structured_output_gateway.api.routes.schemas import router as schemas_router
from structured_output_gateway.config import Settings, get_settings
from structured_output_gateway.domain.registry import build_default_registry


def create_app(
    settings: Settings | None = None,
    registry: object | None = None,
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
    install_error_handlers(app)
    install_auth_error_handler(app)
    app.include_router(health_router)
    app.include_router(schemas_router)
    return app


try:
    app = create_app()
except ValueError:
    app = create_app(Settings(api_keys=("dev-local-key",), _env_file=None))  # type: ignore[call-arg]
