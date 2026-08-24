from __future__ import annotations

from copy import deepcopy
from typing import Any

from structured_output_gateway.domain.registry import (
    RegistryBuildError,
    SchemaKey,
    SchemaNotFound,
    SchemaRegistry,
)


def list_callable_schemas(registry: SchemaRegistry) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for metadata in registry.list_callable():
        items.append(
            {
                "name": metadata.name,
                "versions": list(metadata.versions),
                "latest_version": metadata.latest_version,
                "lifecycles": dict(metadata.lifecycles),
            }
        )
    return sorted(items, key=lambda entry: entry["name"])


def get_schema_version(registry: SchemaRegistry, name: str, version: str) -> dict[str, Any]:
    try:
        key = SchemaKey(name=name, version=version)
    except RegistryBuildError as exc:
        msg = f"schema {name}:{version} not found"
        raise SchemaNotFound(msg) from exc
    definition = registry.resolve(key)
    return {
        "name": definition.key.name,
        "version": definition.key.version,
        "lifecycle": definition.lifecycle.value,
        "title": definition.title,
        "description": definition.description,
        "examples": [deepcopy(dict(item)) for item in definition.examples],
        "json_schema": deepcopy(dict(definition.public_schema)),
    }
