from __future__ import annotations

from dataclasses import dataclass

from structured_output_gateway.domain.classifier import BusinessInvalid
from structured_output_gateway.domain.parsing import ResponseParser
from structured_output_gateway.domain.registry import SchemaDefinition
from structured_output_gateway.domain.schema_validator import SchemaValidator
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.ports.provider import ProviderSuccess


@dataclass(frozen=True, slots=True)
class PipelineSuccess:
    model: CanonicalModel
    canonical_json: str


def run_pipeline(
    success: ProviderSuccess,
    definition: SchemaDefinition,
    source_input: str,
) -> PipelineSuccess:
    parsed = ResponseParser.parse(success)
    model = SchemaValidator.validate(parsed, definition.model_type)
    issues = definition.business_validator.validate(model, source_input)
    if issues:
        raise BusinessInvalid(issues)
    return PipelineSuccess(model=model, canonical_json=model.canonical_json())
