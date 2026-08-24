from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GenerationCommand:
    schema_name: str
    schema_version: str
    input: str
    provider_alias: str = "default"
    model_alias: str = "default"
    request_id: str | None = None
