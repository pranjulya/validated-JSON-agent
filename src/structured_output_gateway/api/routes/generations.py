"""Structured generation endpoint."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from structured_output_gateway.api.dependencies import (
    authenticate_client,
    get_provider,
    get_registry,
    get_repository,
    get_settings,
    get_telemetry,
)
from structured_output_gateway.application.orchestrator import StructuredGenerationService
from structured_output_gateway.config import AppSettings
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import SchemaRegistry
from structured_output_gateway.domain.types import GenerationCommand
from structured_output_gateway.infrastructure.persistence.encryption import (
    PayloadEncryptor,
    build_idempotency_aad,
)
from structured_output_gateway.ports.provider import LLMProviderPort
from structured_output_gateway.ports.repository import GenerationRepositoryPort, IdempotencyRecord
from structured_output_gateway.ports.telemetry import TelemetryPort

router = APIRouter(prefix="/v1/generations", tags=["Generations"])


class GenerationRequestBody(BaseModel):
    """Client request schema for structured generation."""

    schema_name: str = Field(..., description="Name of registered schema (e.g. invoice_extraction)")
    schema_version: str = Field(..., description="Version of schema (e.g. '1')")
    input: str = Field(..., description="Untrusted raw source text for extraction")
    provider: str = Field(default="default", description="Configured provider alias")
    model: str = Field(default="default", description="Configured model alias")

    @field_validator("schema_name")
    @classmethod
    def validate_schema_name(cls, value: str) -> str:
        """Reject invalid schema names at the HTTP boundary."""
        if not value.strip():
            raise ValueError("Schema name cannot be empty or whitespace.")
        return value

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        """Reject versions that cannot form a valid SchemaKey."""
        if not value.isdigit() or int(value) < 1:
            raise ValueError("Schema version must be a positive integer string.")
        return value


@router.post("", status_code=status.HTTP_200_OK)
async def generate_structured_output(
    body: GenerationRequestBody,
    request: Request,
    client_id: str = Depends(authenticate_client),
    settings: AppSettings = Depends(get_settings),
    registry: SchemaRegistry = Depends(get_registry),
    repository: GenerationRepositoryPort = Depends(get_repository),
    provider: LLMProviderPort = Depends(get_provider),
    telemetry: TelemetryPort = Depends(get_telemetry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
) -> JSONResponse:
    """Execute schema-constrained structured generation with multi-layer validation."""
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")

    # Validate input size
    input_bytes = len(body.input.encode("utf-8"))
    if input_bytes > settings.max_payload_bytes:
        raise GatewayError(
            code=FailureCode.PAYLOAD_TOO_LARGE,
            message=f"Input payload ({input_bytes} bytes) exceeds maximum limit of {settings.max_payload_bytes} bytes.",
        )

    # Validate non-empty input
    if not body.input.strip():
        raise GatewayError(
            code=FailureCode.REQUEST_VALIDATION_ERROR,
            message="Input text cannot be empty or whitespace.",
        )

    # Handle Idempotency replay if requested
    encryptor = PayloadEncryptor(settings.idempotency_encryption_key)
    req_hash = hashlib.sha256(
        json.dumps(body.model_dump(), sort_keys=True).encode("utf-8")
    ).hexdigest()

    idempotency_key_hash: str | None = None
    if idempotency_key:
        idempotency_key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        existing_record = await repository.get_idempotency_record(client_id, idempotency_key_hash)

        if existing_record is not None:
            if existing_record.request_hash != req_hash:
                raise GatewayError(
                    code=FailureCode.IDEMPOTENCY_CONFLICT,
                    message="Idempotency key was reused with a different request payload.",
                )
            if existing_record.encrypted_response:
                aad = build_idempotency_aad(client_id, idempotency_key_hash, req_hash)
                try:
                    cached_json_str = encryptor.decrypt(existing_record.encrypted_response, aad)
                except InvalidTag as err:
                    raise GatewayError(
                        code=FailureCode.INTERNAL_ERROR,
                        message="Cached idempotency payload could not be verified.",
                    ) from err
                cached_response = json.loads(cached_json_str)
                return JSONResponse(
                    status_code=status.HTTP_200_OK,
                    content=cached_response,
                    headers={"X-Request-ID": request_id, "X-Idempotent-Replay": "true"},
                )

    # Orchestrate generation
    service = StructuredGenerationService(
        registry=registry,
        provider=provider,
        repository=repository,
        telemetry=telemetry,
        deadline_seconds=settings.request_deadline_seconds,
        max_validation_repairs=settings.max_validation_repairs,
        max_total_provider_calls=settings.max_total_provider_calls,
    )

    command = GenerationCommand(
        schema_name=body.schema_name,
        schema_version=body.schema_version,
        input_text=body.input,
        provider_alias=body.provider,
        model_alias=body.model,
        client_id=client_id,
        request_id=request_id,
        idempotency_key=idempotency_key,
        correlation_id=correlation_id,
    )

    result = await service.execute(command)

    response_payload = {
        "request_id": result.request_id,
        "schema_name": result.schema_name,
        "schema_version": result.schema_version,
        "status": "success",
        "data": result.data,
        "metadata": {
            "logical_attempts": result.metadata.logical_attempts,
            "provider_calls": result.metadata.provider_calls,
            "validation_retries": result.metadata.validation_retries,
            "provider_retries": result.metadata.provider_retries,
            "repaired": result.metadata.repaired,
        },
    }

    # Store idempotency record if key was provided
    if idempotency_key and idempotency_key_hash is not None:
        aad = build_idempotency_aad(client_id, idempotency_key_hash, req_hash)
        encrypted_str = encryptor.encrypt(json.dumps(response_payload), aad)
        await repository.save_idempotency_record(
            IdempotencyRecord(
                client_id=client_id,
                idempotency_key_hash=idempotency_key_hash,
                request_hash=req_hash,
                status="SUCCEEDED",
                encrypted_response=encrypted_str,
                expires_at=datetime.now(UTC) + timedelta(hours=24),
            )
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=response_payload,
        headers={"X-Request-ID": request_id},
    )
