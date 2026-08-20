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
