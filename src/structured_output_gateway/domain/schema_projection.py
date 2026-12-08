"""Schema projection for public discovery and provider-safe structured outputs."""

import copy
from typing import Any

from pydantic import BaseModel

UNSUPPORTED_STRICT_KEYWORDS = ("title", "default", "minLength", "maxLength")


class SchemaProjector:
    """Produces public JSON Schema and provider-safe structured output projections."""

    @staticmethod
    def generate_public_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
        """Generate public standard JSON Schema from Pydantic model."""
        return model_cls.model_json_schema()

    @classmethod
    def generate_provider_schema(
        cls,
        model_cls: type[BaseModel],
        schema_name: str,
    ) -> dict[str, Any]:
        """Generate OpenAI-compatible strict structured output JSON Schema."""
        base_schema = copy.deepcopy(model_cls.model_json_schema())
        cleaned_schema = cls._clean_for_provider(base_schema)

        return {
            "name": schema_name,
            "strict": True,
            "schema": cleaned_schema,
        }

    @classmethod
    def _clean_for_provider(cls, schema: dict[str, Any]) -> dict[str, Any]:
        """Recursively transform JSON schema into strict OpenAI structured outputs subset."""
        if not isinstance(schema, dict):
            return schema

        # Strict mode rejects these keywords; Pydantic re-enforces every constraint afterwards.
        for keyword in UNSUPPORTED_STRICT_KEYWORDS:
            schema.pop(keyword, None)

        # Handle object types
        if schema.get("type") == "object":
            schema["additionalProperties"] = False
            properties = schema.get("properties", {})
            for key, prop in list(properties.items()):
                properties[key] = cls._clean_for_provider(prop)

            # Strict OpenAI schemas require all properties to be in 'required'
            # Optional fields use 'anyOf': [{'type': 'T'}, {'type': 'null'}]
            if properties:
                schema["required"] = list(properties.keys())

        # Handle array types
        elif schema.get("type") == "array" and "items" in schema:
            schema["items"] = cls._clean_for_provider(schema["items"])

        # Handle anyOf / $defs
        if "$defs" in schema:
            for def_key, def_val in list(schema["$defs"].items()):
                schema["$defs"][def_key] = cls._clean_for_provider(def_val)

        if "anyOf" in schema:
            schema["anyOf"] = [cls._clean_for_provider(sub) for sub in schema["anyOf"]]

        return schema
