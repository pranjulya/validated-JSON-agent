from __future__ import annotations

import json
import re
import uuid

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator

from structured_output_gateway.api.auth import _RequireApiKey
from structured_output_gateway.api.errors import build_error_response
from structured_output_gateway.api.limits import limiter_key
from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.domain.failures import Failure, FailureCode

router = APIRouter(prefix="/v1", tags=["generations"])

_CORRELATION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_name: str
    schema_version: str
    input: str
    provider: str = "default"
    model: str = "default"

    @field_validator("provider", "model")
    @classmethod
    def _must_be_default(cls, value: str) -> str:
        if value != "default":
            msg = "must be 'default'"
            raise ValueError(msg)
        return value

    @field_validator("input")
    @classmethod
    def _non_empty_after_trim(cls, value: str) -> str:
        if not value.strip():
            msg = "input must be non-empty after trim"
            raise ValueError(msg)
        return value.strip()


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    rid = f"req_{uuid.uuid4().hex}"
    request.state.request_id = rid
    return rid


def _correlation_id(request: Request, x_correlation_id: str | None) -> str | None:
    if x_correlation_id and _CORRELATION_RE.match(x_correlation_id):
        return x_correlation_id
    return None


@router.post("/generations", dependencies=[_RequireApiKey])
def create_generation(
    body: GenerationRequest,
    request: Request,
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
) -> JSONResponse:
    rid = _request_id(request)
    corr = _correlation_id(request, x_correlation_id) or rid

    settings = getattr(request.app.state, "settings", None)
    max_input_bytes = getattr(settings, "max_input_bytes", 102400) if settings is not None else 102400

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > 110 * 1024:
                failure = Failure.from_code(FailureCode.PAYLOAD_TOO_LARGE)
                response = build_error_response(request=request, failure=failure)
                response.headers["X-Correlation-ID"] = corr
                return response
        except ValueError:
            pass

    if len(body.input.encode("utf-8")) > max_input_bytes:
        failure = Failure.from_code(FailureCode.PAYLOAD_TOO_LARGE)
        response = build_error_response(request=request, failure=failure)
        response.headers["X-Correlation-ID"] = corr
        return response

    auth_header = request.headers.get("authorization", "") if hasattr(request, "headers") else ""
    token = None
    if auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer ") :].strip()
    key_hash = limiter_key(token)

    rate_limiter = getattr(request.app.state, "rate_limiter", None)
    concurrency_limiter = getattr(request.app.state, "concurrency_limiter", None)

    if rate_limiter is not None and not rate_limiter.allow(key_hash):
        failure = Failure.from_code(FailureCode.RATE_LIMITED_BY_GATEWAY)
        response = build_error_response(request=request, failure=failure)
        response.headers["X-Correlation-ID"] = corr
        return response

    acquired = False
    if concurrency_limiter is not None:
        acquired = concurrency_limiter.acquire(key_hash)
        if not acquired:
            failure = Failure.from_code(FailureCode.RATE_LIMITED_BY_GATEWAY)
            response = build_error_response(request=request, failure=failure)
            response.headers["X-Correlation-ID"] = corr
            return response

    try:
        from datetime import UTC, datetime

        from structured_output_gateway.ports.repository import (
            PersistenceFailed,
            RequestMetadata,
        )

        repo = getattr(request.app.state, "generation_repository", None)
        hmac_key = getattr(request.app.state, "input_hmac_key", None)
        if repo is not None:
            try:
                fingerprint = None
                if hmac_key is not None:
                    from structured_output_gateway.ports.repository import input_fingerprint

                    fingerprint = input_fingerprint(key=hmac_key, source=body.input)
                from structured_output_gateway.api.auth import client_id_from_token

                client_id = client_id_from_token(token or "unauthenticated")
                repo.record_request(
                    RequestMetadata(
                        request_id=rid,
                        schema_name=body.schema_name,
                        schema_version=body.schema_version,
                        received_at=datetime.now(tz=UTC),
                        input_bytes=len(body.input.encode("utf-8")),
                        client_id=client_id,
                        provider_alias=body.provider,
                        model_alias=body.model,
                        input_fingerprint=fingerprint,
                    )
                )
            except PersistenceFailed as exc:
                from structured_output_gateway.domain.classifier import FailureClassifier

                failure = FailureClassifier.classify(exc)
                response = build_error_response(request=request, failure=failure)
                response.headers["X-Correlation-ID"] = corr
                return response

        service = getattr(request.app.state, "generation_service", None)
        if service is None:
            failure = Failure.from_code(FailureCode.INTERNAL_ERROR)
            response = build_error_response(request=request, failure=failure)
            response.headers["X-Correlation-ID"] = corr
            return response

        command = GenerationCommand(
            schema_name=body.schema_name,
            schema_version=body.schema_version,
            input=body.input,
            provider_alias=body.provider,
            model_alias=body.model,
            request_id=rid,
        )
        try:
            outcome = service.generate(command)
        except Exception as exc:
            from structured_output_gateway.domain.classifier import FailureClassifier

            failure = FailureClassifier.classify(exc)
            if repo is not None:
                try:
                    from structured_output_gateway.ports.repository import FailureMetadata

                    repo.complete_failure(
                        FailureMetadata(
                            request_id=rid,
                            completed_at=datetime.now(tz=UTC),
                            code=failure.code,
                            cause_code=failure.cause_code,
                            logical_attempts=1,
                            provider_calls=0,
                        )
                    )
                except PersistenceFailed as pexc:
                    failure = FailureClassifier.classify(pexc)
            response = build_error_response(request=request, failure=failure)
            response.headers["X-Correlation-ID"] = corr
            return response

        from structured_output_gateway.application.structured_generation import (
            GenerationResult,
        )

        if isinstance(outcome, GenerationResult):
            if repo is not None:
                last_exc: Exception | None = None
                for _ in range(3):
                    try:
                        from structured_output_gateway.ports.repository import SuccessMetadata

                        repo.complete_success(
                            SuccessMetadata(
                                request_id=rid,
                                completed_at=datetime.now(tz=UTC),
                                logical_attempts=outcome.attempts,
                                provider_calls=outcome.provider_calls,
                            )
                        )
                        last_exc = None
                        break
                    except PersistenceFailed as exc:
                        last_exc = exc
                if last_exc is not None:
                    from structured_output_gateway.domain.classifier import FailureClassifier

                    failure = FailureClassifier.classify(last_exc)
                    response = build_error_response(request=request, failure=failure)
                    response.headers["X-Correlation-ID"] = corr
                    return response
            try:
                data = json.loads(outcome.canonical_json)
            except (json.JSONDecodeError, ValueError):
                data = {}
            body_out = {
                "request_id": rid,
                "schema_name": body.schema_name,
                "schema_version": body.schema_version,
                "status": "success",
                "data": data,
                "metadata": {
                    "logical_attempts": outcome.attempts,
                    "provider_calls": outcome.provider_calls,
                    "validation_retries": getattr(outcome, "attempts", 1) - 1 if hasattr(outcome, "attempts") else 0,
                    "provider_retries": max(0, outcome.provider_calls - outcome.attempts),
                    "repaired": outcome.attempts > 1,
                },
            }
            response = JSONResponse(status_code=200, content=body_out)
            response.headers["X-Request-ID"] = rid
            response.headers["X-Correlation-ID"] = corr
            return response

        failure = outcome.failure
        if repo is not None:
            try:
                from structured_output_gateway.ports.repository import FailureMetadata

                repo.complete_failure(
                    FailureMetadata(
                        request_id=rid,
                        completed_at=datetime.now(tz=UTC),
                        code=failure.code,
                        cause_code=failure.cause_code,
                        logical_attempts=getattr(outcome, "attempts", 1),
                        provider_calls=getattr(outcome, "provider_calls", 0),
                    )
                )
            except PersistenceFailed as pexc:
                from structured_output_gateway.domain.classifier import FailureClassifier

                failure = FailureClassifier.classify(pexc)
        response = build_error_response(request=request, failure=failure)
        response.headers["X-Correlation-ID"] = corr
        return response
    finally:
        if acquired and concurrency_limiter is not None:
            concurrency_limiter.release(key_hash)
