"""Health and readiness check endpoints."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from structured_output_gateway import __version__
from structured_output_gateway.api.dependencies import (
    get_database,
    get_registry,
    persistence_backend,
)
from structured_output_gateway.domain.registry import SchemaRegistry

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", status_code=status.HTTP_200_OK)
async def liveness() -> dict[str, str]:
    """Liveness probe returning process status."""
    return {"status": "alive", "version": __version__}


@router.get("/ready", status_code=status.HTTP_200_OK)
async def readiness(
    registry: SchemaRegistry = Depends(get_registry),
) -> JSONResponse:
    """Readiness probe checking the registry and the configured persistence backend.

    Never probes the LLM provider to avoid false positive downtime flaps.
    """
    callable_schemas = registry.list_callable_schemas()
    if not callable_schemas:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "reason": "No schemas loaded in registry."},
        )

    backend = persistence_backend()
    database = get_database()
    if database is not None and not await database.ping():
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "persistence": backend, "database": "unreachable"},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ready",
            "version": __version__,
            "schemas_loaded": len(callable_schemas),
            "persistence": backend,
            "database": "connected" if database is not None else "not_configured",
        },
    )
