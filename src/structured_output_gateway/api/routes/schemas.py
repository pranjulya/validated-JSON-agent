"""Schema discovery endpoints."""

from typing import Any

from fastapi import APIRouter, Depends

from structured_output_gateway.api.dependencies import authenticate_client, get_registry
from structured_output_gateway.domain.registry import SchemaRegistry
from structured_output_gateway.domain.types import SchemaKey

router = APIRouter(prefix="/v1/schemas", tags=["Schemas"])


@router.get("")
async def list_schemas(
    _client_id: str = Depends(authenticate_client),
    registry: SchemaRegistry = Depends(get_registry),
) -> dict[str, Any]:
    """List all callable schema versions with lifecycle and latest_version."""
    summaries = registry.list_callable_schemas()
    return {
        "schemas": [
            {
                "name": s.name,
                "versions": s.versions,
                "latest_version": s.latest_version,
                "lifecycles": s.lifecycles,
            }
            for s in summaries
        ]
    }


@router.get("/{schema_name}/versions/{schema_version}")
async def get_schema_version_details(
    schema_name: str,
    schema_version: str,
    _client_id: str = Depends(authenticate_client),
    registry: SchemaRegistry = Depends(get_registry),
) -> dict[str, Any]:
    """Get public schema details and application JSON Schema for a specific version."""
    key = SchemaKey(name=schema_name, version=schema_version)
    definition = registry.resolve(key)

    return {
        "schema_name": definition.key.name,
        "schema_version": definition.key.version,
        "title": definition.title,
        "description": definition.description,
        "lifecycle": definition.lifecycle.value,
        "max_output_tokens": definition.max_output_tokens,
        "json_schema": definition.public_schema,
        "examples": definition.examples,
    }
