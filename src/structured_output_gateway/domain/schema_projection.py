from __future__ import annotations

import sys
from copy import deepcopy
from typing import Any, cast

from pydantic import BaseModel

OPENAI_STRUCTURED_OUTPUT_STRICT = "openai_structured_output_strict"

_DROP_KEYS = frozenset(
    {
        "format",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "default",
        "title",
        "multipleOf",
        "minItems",
        "maxItems",
        "minProperties",
        "maxProperties",
        "uniqueItems",
    }
)
_UNSUPPORTED_TYPE_KEYS = frozenset(
    {
        "oneOf",
        "allOf",
        "if",
        "then",
        "else",
        "not",
        "unevaluatedProperties",
        "dependentSchemas",
        "prefixItems",
        "patternProperties",
        "propertyNames",
    }
)


class ProjectionError(ValueError):
    pass


GATEWAY_SCHEMA_NAME_KEY = "x-gateway-schema-name"


def provider_schema_name(model: type[BaseModel]) -> str:
    module = sys.modules.get(model.__module__)
    name = getattr(model, "SCHEMA_NAME", None) or getattr(module, "SCHEMA_NAME", None)
    version = getattr(model, "SCHEMA_VERSION", None) or getattr(module, "SCHEMA_VERSION", None)
    if isinstance(name, str) and isinstance(version, str) and name and version:
        return f"{name}_v{version}"
    return "gateway_schema"


def _assert_ref_resolvable(ref: str, root: dict[str, Any]) -> None:
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise ProjectionError(f"unsupported $ref {ref!r}")
    name = ref[len(prefix) :]
    defs = root.get("$defs")
    if not isinstance(defs, dict) or name not in defs:
        raise ProjectionError(f"unresolvable $ref {ref!r}")


def _is_null_schema(node: dict[str, Any]) -> bool:
    return node.get("type") == "null" and set(node.keys()) <= {"type", "description"}


def _rewrite_nullable(any_of: list[Any], root: dict[str, Any]) -> dict[str, Any]:
    if len(any_of) != 2:
        raise ProjectionError("anyOf is not a simple nullable union")
    projected = [_project_node(item, root) for item in any_of]
    if not all(isinstance(item, dict) for item in projected):
        raise ProjectionError("anyOf is not a simple nullable union")
    typed = [item for item in projected if isinstance(item, dict)]
    nulls = [item for item in typed if _is_null_schema(item)]
    others = [item for item in typed if not _is_null_schema(item)]
    if len(nulls) != 1 or len(others) != 1:
        raise ProjectionError("anyOf is not a simple nullable union")
    other = others[0]
    if "$ref" in other:
        if set(other.keys()) <= {"$ref", "description"}:
            result: dict[str, Any] = {"anyOf": [other, {"type": "null"}]}
            if "description" in other:
                result["description"] = other["description"]
            return result
        raise ProjectionError("nullable $ref has extra unsupported keys")
    json_type = other.get("type")
    if not isinstance(json_type, str):
        raise ProjectionError("nullable union has no representable JSON type")
    merged = {key: value for key, value in other.items() if key != "type"}
    merged["type"] = [json_type, "null"]
    return merged


def _project_node(node: Any, root: dict[str, Any]) -> Any:
    if not isinstance(node, dict):
        return deepcopy(node)
    for key in _UNSUPPORTED_TYPE_KEYS:
        if key in node:
            raise ProjectionError(f"unsupported JSON Schema construct {key}")
    if "$ref" in node:
        _assert_ref_resolvable(str(node["$ref"]), root)
        ref_node: dict[str, Any] = {"$ref": node["$ref"]}
        if isinstance(node.get("description"), str):
            ref_node["description"] = node["description"]
        return ref_node

    out: dict[str, Any] = {}
    if "anyOf" in node:
        if not isinstance(node["anyOf"], list):
            raise ProjectionError("anyOf must be a list")
        rewritten = _rewrite_nullable(node["anyOf"], root)
        out.update(rewritten)

    for key, value in node.items():
        if key in _DROP_KEYS or key == "anyOf":
            continue
        if key == "properties":
            if not isinstance(value, dict):
                raise ProjectionError("properties must be an object")
            out[key] = {
                prop: _project_node(prop_schema, root) for prop, prop_schema in value.items()
            }
        elif key == "$defs":
            if not isinstance(value, dict):
                raise ProjectionError("$defs must be an object")
            out[key] = {name: _project_node(defn, root) for name, defn in value.items()}
        elif key == "items":
            if isinstance(value, list):
                raise ProjectionError("tuple items are unsupported")
            out[key] = _project_node(value, root)
        elif key == "additionalProperties":
            if value is True:
                raise ProjectionError("additionalProperties true changes extra-field semantics")
            if isinstance(value, dict):
                raise ProjectionError("mapped additionalProperties is unsupported")
            out[key] = value
        else:
            out[key] = _project_node(value, root) if isinstance(value, dict) else deepcopy(value)

    json_type = out.get("type")
    is_object = json_type == "object" or (isinstance(json_type, list) and "object" in json_type)
    if is_object:
        if "properties" not in out:
            raise ProjectionError("object schema is missing properties")
        additional = out.get("additionalProperties", False)
        if additional is not False:
            raise ProjectionError("object schema must forbid additional properties")
        out["additionalProperties"] = False
        out["required"] = list(out["properties"].keys())
    return out


class SchemaProjector:
    @staticmethod
    def public_schema(model: type[BaseModel]) -> dict[str, Any]:
        return model.model_json_schema()

    @staticmethod
    def provider_schema(
        model: type[BaseModel],
        capability: str | None = None,
    ) -> dict[str, Any]:
        if capability != OPENAI_STRUCTURED_OUTPUT_STRICT:
            raise ProjectionError(
                f"unsupported projection capability {capability!r}; "
                f"expected {OPENAI_STRUCTURED_OUTPUT_STRICT!r}"
            )
        public = deepcopy(SchemaProjector.public_schema(model))
        projected = _project_node(public, public)
        if not isinstance(projected, dict):
            raise ProjectionError("projected schema must be an object")
        projected[GATEWAY_SCHEMA_NAME_KEY] = provider_schema_name(model)
        return cast(dict[str, Any], projected)
