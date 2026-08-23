from __future__ import annotations

from copy import deepcopy
from typing import Any

from pydantic import BaseModel


class SchemaProjector:
    @staticmethod
    def public_schema(model: type[BaseModel]) -> dict[str, Any]:
        return model.model_json_schema()

    @staticmethod
    def provider_schema(
        model: type[BaseModel], capability: str | None = None
    ) -> dict[str, Any]:
        return deepcopy(SchemaProjector.public_schema(model))
