"""Health and readiness check endpoints."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from structured_output_gateway import __version__
from structured_output_gateway.api.dependencies import get_registry, get_repository
from structured_output_gateway.domain.registry import SchemaRegistry
from structured_output_gateway.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
)
from structured_output_gateway.ports.repository import GenerationRepositoryPort

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", status_code=status.HTTP_200_OK)
async def liveness() -> dict[str, str]:
    """Liveness probe returning process status."""
    return {"status": "alive", "version": __version__}


@router.get("/ready", status_code=status.HTTP_200_OK)
async def readiness(
    registry: SchemaRegistry = Depends(get_registry),
    repo: GenerationRepositoryPort = Depends(get_repository),
) -> JSONResponse:
    """Readiness probe checking registry and local repository state.

    Never probes the LLM provider to avoid false positive downtime flaps.
    """
    callable_schemas = registry.list_callable_schemas()
    if not callable_schemas:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "reason": "No schemas loaded in registry."},
        )

    database = "in_memory"
    if isinstance(repo, SQLAlchemyGenerationRepository):
        try:
            await repo.ping()
            database = "connected"
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "reason": "Audit database unreachable."},
            )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ready",
            "version": __version__,
            "schemas_loaded": len(callable_schemas),
            "database": database,
        },
    )
