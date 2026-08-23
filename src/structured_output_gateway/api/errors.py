from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure
from structured_output_gateway.domain.registry import SchemaNotFound, SchemaVersionDisabled


def _request_id() -> str:
    return f"req_{uuid.uuid4().hex}"


def _envelope(
    *,
    failure: Failure,
    request_id: str,
) -> dict[str, Any]:
    return {
        "error": {
            "code": failure.code.value,
            "message": failure.public_message,
            "request_id": request_id,
            "retryable": failure.envelope_retryable,
        }
    }


def build_error_response(
    *,
    request: Request,
    failure: Failure,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or _request_id()
    request.state.request_id = request_id
    body = _envelope(
        failure=failure,
        request_id=request_id,
    )
    response = JSONResponse(status_code=failure.http_status, content=body)
    response.headers["X-Request-ID"] = request_id
    return response


def install_error_handlers(app: Any) -> None:
    @app.exception_handler(SchemaNotFound)  # type: ignore[untyped-decorator]
    async def _not_found(_request: Request, exc: SchemaNotFound) -> JSONResponse:
        return build_error_response(
            request=_request,
            failure=FailureClassifier.classify(exc),
        )

    @app.exception_handler(SchemaVersionDisabled)  # type: ignore[untyped-decorator]
    async def _disabled(_request: Request, exc: SchemaVersionDisabled) -> JSONResponse:
        return build_error_response(
            request=_request,
            failure=FailureClassifier.classify(exc),
        )
