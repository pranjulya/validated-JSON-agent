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
from structured_output_gateway.infrastructure.observability.logging import (
    get_logger as _get_logger,  # noqa: F401
)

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


def _emit(request: Request, event_name: str, fields: dict[str, object]) -> None:
    try:
        tel = getattr(request.app.state, "telemetry", None)
        if tel is not None and hasattr(tel, "emit"):
            tel.emit(event_name, dict(fields))
    except Exception:
        pass


def _correlation_id(request: Request, x_correlation_id: str | None) -> str | None:
    if x_correlation_id and _CORRELATION_RE.match(x_correlation_id):
        return x_correlation_id
    return None


@router.post("/generations", dependencies=[_RequireApiKey])
def create_generation(
    body: GenerationRequest,
    request: Request,
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    rid = _request_id(request)
    corr = _correlation_id(request, x_correlation_id) or rid

    _emit(
        request,
        "generation.received",
        {
            "request_id": rid,
            "schema": body.schema_name,
            "version": body.schema_version,
            "schema_name": body.schema_name,
            "schema_version": body.schema_version,
        },
    )

    # Idempotency-Key validation: 422 if present but malformed (not 409)
    if idempotency_key is not None:
        from structured_output_gateway.infrastructure.persistence.crypto import (
            verify_idempotency_key,
        )

        try:
            verify_idempotency_key(idempotency_key)
        except ValueError:
            failure = Failure.from_code(FailureCode.REQUEST_VALIDATION_ERROR)
            response = build_error_response(request=request, failure=failure)
            response.headers["X-Correlation-ID"] = corr
            return response

    # Schema allowlist -> 403 before provider/prompt
    from structured_output_gateway.api.auth import is_schema_allowed as _is_allowed_schema

    if not _is_allowed_schema(request, body.schema_name, body.schema_version):
        failure = Failure.from_code(FailureCode.FORBIDDEN)
        response = build_error_response(request=request, failure=failure)
        response.headers["X-Correlation-ID"] = corr
        return response

    settings = getattr(request.app.state, "settings", None)
    max_input_bytes = (
        getattr(settings, "max_input_bytes", 102400) if settings is not None else 102400
    )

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
        idem_encryption_key = getattr(request.app.state, "idempotency_encryption_key", None)
        session_factory = getattr(request.app.state, "session_factory", None)
        from structured_output_gateway.api.auth import client_id_from_token

        client_id = client_id_from_token(token or "unauthenticated")

        # Idempotency acquire/replay before any new generation
        idem_request_hash: str | None = None
        if (
            idempotency_key is not None
            and session_factory is not None
            and idem_encryption_key is not None
        ):
            from structured_output_gateway.infrastructure.persistence.crypto import (
                canonical_request_hash,
            )

            canonical_body: dict[str, object] = {
                "input": body.input,
                "model": body.model,
                "provider": body.provider,
                "schema_name": body.schema_name,
                "schema_version": body.schema_version,
            }
            idem_request_hash = canonical_request_hash(canonical_body)
            ttl = int(getattr(request.app.state, "idempotency_ttl_seconds", 86400) or 86400)
            # Compute deadline from request if available, else 60s from now
            from datetime import timedelta as _timedelta

            idem_deadline = datetime.now(tz=UTC) + _timedelta(seconds=60)
            try:
                from structured_output_gateway.infrastructure.persistence.idempotency import (
                    acquire_or_replay,
                )

                idem_result = acquire_or_replay(
                    session_factory,
                    idem_encryption_key,
                    client_id=client_id,
                    idempotency_key=idempotency_key,
                    request_hash=idem_request_hash,
                    generation_request_id=rid,
                    ttl_seconds=ttl,
                    deadline=idem_deadline,
                )
            except Exception as exc:  # pragma: no cover - persistence failure maps to 503
                from structured_output_gateway.domain.classifier import FailureClassifier
                from structured_output_gateway.ports.repository import PersistenceFailed as _PF2

                failure = FailureClassifier.classify(_PF2(str(exc)))
                response = build_error_response(request=request, failure=failure)
                response.headers["X-Correlation-ID"] = corr
                return response
            if idem_result is not None:
                if idem_result.get("conflict"):
                    failure = Failure.from_code(FailureCode.IDEMPOTENCY_CONFLICT)
                    response = build_error_response(request=request, failure=failure)
                    response.headers["X-Correlation-ID"] = corr
                    return response
                if idem_result.get("deadline_exceeded"):
                    failure = Failure.from_code(FailureCode.DEADLINE_EXCEEDED)
                    response = build_error_response(request=request, failure=failure)
                    response.headers["X-Correlation-ID"] = corr
                    return response
                if idem_result.get("replay"):
                    status_code = int(idem_result.get("http_status", 200))
                    replay_body: dict[str, object] = idem_result.get("body", {})
                    response = JSONResponse(status_code=status_code, content=replay_body)
                    response.headers["X-Request-ID"] = str(replay_body.get("request_id", rid))
                    response.headers["X-Correlation-ID"] = corr
                    return response
                if idem_result.get("coalesce"):
                    # acquire_or_replay already waits/replays in this branch; handle replay above
                    pass

        if repo is not None:
            try:
                fingerprint = None
                if hmac_key is not None:
                    from structured_output_gateway.ports.repository import input_fingerprint

                    fingerprint = input_fingerprint(key=hmac_key, source=body.input)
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
        outcome = None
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
            # Persist terminal failure as replayable FAILED for idempotent callers
            if (
                idempotency_key is not None
                and session_factory is not None
                and idem_encryption_key is not None
                and idem_request_hash is not None
            ):
                try:
                    from structured_output_gateway.api.errors import (
                        envelope_for_idempotency as _idem_env_exc,
                    )

                    env = _idem_env_exc(failure=failure, request_id=rid)
                    from structured_output_gateway.infrastructure.persistence.idempotency import (
                        complete_idempotency as _complete_exc,
                    )

                    _complete_exc(
                        session_factory,
                        idem_encryption_key,
                        client_id=client_id,
                        idempotency_key=idempotency_key,
                        request_hash=idem_request_hash,
                        http_status=failure.http_status,
                        response_body={"error": env["error"]},
                    )
                except Exception:
                    pass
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
                    if (
                        idempotency_key is not None
                        and session_factory is not None
                        and idem_encryption_key is not None
                        and idem_request_hash is not None
                    ):
                        try:
                            from structured_output_gateway.api.errors import (
                                envelope_for_idempotency as _idem_env_persist,
                            )

                            env2 = _idem_env_persist(failure=failure, request_id=rid)
                            from structured_output_gateway.infrastructure.persistence.idempotency import (
                                complete_idempotency as _complete_persist,
                            )

                            _complete_persist(
                                session_factory,
                                idem_encryption_key,
                                client_id=client_id,
                                idempotency_key=idempotency_key,
                                request_hash=idem_request_hash,
                                http_status=failure.http_status,
                                response_body={"error": env2["error"]},
                            )
                        except Exception:
                            pass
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
                    "validation_retries": getattr(outcome, "attempts", 1) - 1
                    if hasattr(outcome, "attempts")
                    else 0,
                    "provider_retries": max(0, outcome.provider_calls - outcome.attempts),
                    "repaired": outcome.attempts > 1,
                },
            }
            # Complete idempotency with 200 + encrypted body before returning
            if (
                idempotency_key is not None
                and session_factory is not None
                and idem_encryption_key is not None
                and idem_request_hash is not None
            ):
                try:
                    from structured_output_gateway.infrastructure.persistence.idempotency import (
                        complete_idempotency,
                    )

                    complete_idempotency(
                        session_factory,
                        idem_encryption_key,
                        client_id=client_id,
                        idempotency_key=idempotency_key,
                        request_hash=idem_request_hash,
                        http_status=200,
                        response_body=body_out,
                    )
                except Exception:
                    pass
            _emit(
                request,
                "generation.succeeded",
                {
                    "schema": body.schema_name,
                    "version": body.schema_version,
                    "repaired": outcome.attempts > 1,
                    "latency_seconds": 0.0,
                    "request_id": rid,
                    "schema_name": body.schema_name,
                    "schema_version": body.schema_version,
                },
            )
            response = JSONResponse(status_code=200, content=body_out)
            response.headers["X-Request-ID"] = rid
            response.headers["X-Correlation-ID"] = corr
            return response

        failure = outcome.failure
        _emit(
            request,
            "generation.failed",
            {
                "schema": failure.code.value,
                "version": body.schema_version,
                "failure_code": failure.code.value,
                "request_id": rid,
                "schema_name": body.schema_name,
                "schema_version": body.schema_version,
            },
        )
        # For failed outcomes, also complete idempotency + audit
        if (
            idempotency_key is not None
            and session_factory is not None
            and idem_encryption_key is not None
            and idem_request_hash is not None
        ):
            try:
                from structured_output_gateway.api.errors import (
                    envelope_for_idempotency as _idem_envelope,
                )

                failure_for_idem = failure
                # If repo complete_success would have failed (PERSISTENCE_ERROR case), the outcome.failure is already PERSISTENCE_ERROR
                envelope = _idem_envelope(failure=failure_for_idem, request_id=rid)
                body_for_idem = {"error": envelope["error"]}
                # Include error envelope as the body to replay
                from structured_output_gateway.infrastructure.persistence.idempotency import (
                    complete_idempotency as _complete_idem2,
                )

                _complete_idem2(
                    session_factory,
                    idem_encryption_key,
                    client_id=client_id,
                    idempotency_key=idempotency_key,
                    request_hash=idem_request_hash,
                    http_status=failure.http_status,
                    response_body=body_for_idem,
                )
            except Exception:
                pass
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
                # For persist-failed success, store FAILED 503 encrypted so replay does not return trusted data (D12)
                if (
                    idempotency_key is not None
                    and session_factory is not None
                    and idem_encryption_key is not None
                    and idem_request_hash is not None
                ):
                    try:
                        from structured_output_gateway.api.errors import (
                            envelope_for_idempotency as _idem_envelope2,
                        )
                        from structured_output_gateway.infrastructure.persistence.idempotency import (
                            complete_idempotency as _complete_idem3,
                        )

                        envelope2 = _idem_envelope2(failure=failure, request_id=rid)
                        _complete_idem3(
                            session_factory,
                            idem_encryption_key,
                            client_id=client_id,
                            idempotency_key=idempotency_key,
                            request_hash=idem_request_hash,
                            http_status=failure.http_status,
                            response_body={"error": envelope2["error"]},
                        )
                    except Exception:
                        pass
        response = build_error_response(request=request, failure=failure)
        response.headers["X-Correlation-ID"] = corr
        return response
    finally:
        if acquired and concurrency_limiter is not None:
            concurrency_limiter.release(key_hash)
