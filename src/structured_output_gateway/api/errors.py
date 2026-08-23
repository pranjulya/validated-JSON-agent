from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


def _request_id() -> str:
    return f"req_{uuid.uuid4().hex}"


def _envelope(
    *,
    code: str,
    message: str,
    request_id: str,
    retryable: bool,
    status_code: int,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
            "retryable": retryable,
        }
    }


def build_error_response(
    *,
    request: Request,
    code: str,
    message: str,
    status_code: int,
    retryable: bool = False,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or _request_id()
    request.state.request_id = request_id
    body = _envelope(
        code=code,
        message=message,
        request_id=request_id,
        retryable=retryable,
        status_code=status_code,
    )
    response = JSONResponse(status_code=status_code, content=body)
    response.headers["X-Request-ID"] = request_id
    return response


def install_error_handlers(app: Any) -> None:
    from structured_output_gateway.domain.registry import SchemaNotFound, SchemaVersionDisabled

    @app.exception_handler(SchemaNotFound)  # type: ignore[untyped-decorator]
    async def _not_found(_request: Request, exc: SchemaNotFound) -> JSONResponse:
        del exc
        return build_error_response(
            request=_request,
            code="SCHEMA_NOT_FOUND",
            message="Schema not found.",
            status_code=404,
            retryable=False,
        )

    @app.exception_handler(SchemaVersionDisabled)  # type: ignore[untyped-decorator]
    async def _disabled(_request: Request, exc: SchemaVersionDisabled) -> JSONResponse:
        del exc
        return build_error_response(
            request=_request,
            code="SCHEMA_VERSION_DISABLED",
            message="Schema version is disabled.",
            status_code=409,
            retryable=False,
        )
