"""Provider-safe schema projection must avoid keywords OpenAI strict mode rejects."""

from typing import Any

from structured_output_gateway.domain.registry import create_default_registry
from structured_output_gateway.domain.types import SchemaKey


def _keys(node: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            if key != "properties":
                found |= _keys(value)
            else:
                for prop in value.values():
                    found |= _keys(prop)
    elif isinstance(node, list):
        for item in node:
            found |= _keys(item)
    return found


def test_provider_schemas_have_no_unsupported_keywords() -> None:
    registry = create_default_registry()
    for name in ("customer_profile", "invoice_extraction", "support_ticket"):
        schema = registry.resolve(SchemaKey(name=name, version="1")).provider_schema
        assert schema["strict"] is True
        used = _keys(schema["schema"])
        assert not used & {"title", "default", "minLength", "maxLength"}, (name, used)
