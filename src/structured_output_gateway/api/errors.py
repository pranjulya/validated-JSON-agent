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


def _details(failure: Failure) -> list[dict[str, str]] | None:
    if not failure.issues:
        return None
    items: list[dict[str, str]] = []
    for issue in list(failure.issues)[:20]:
        code = str(getattr(issue, "code", "UNKNOWN") or "UNKNOWN")
        path = str(getattr(issue, "path", "") or "")
        items.append({"code": code, "path": path})
    items.sort(key=lambda entry: (entry["path"], entry["code"]))
    return items


def _envelope(
    *,
    failure: Failure,
    request_id: str,
) -> dict[str, Any]:
    details = _details(failure)
    error: dict[str, Any] = {
        "code": failure.code.value,
        "message": failure.public_message,
        "request_id": request_id,
        "retryable": failure.envelope_retryable,
    }
    if details is not None:
        error["details"] = details
    return {"error": error}


envelope_for_idempotency = _envelope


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
    from fastapi.exceptions import RequestValidationError

    from structured_output_gateway.domain.failures import FailureCode

    @app.exception_handler(RequestValidationError)  # type: ignore[untyped-decorator]
    async def _request_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        if not isinstance(rid, str) or not rid:
            rid = _request_id()
            request.state.request_id = rid
        details: list[dict[str, str]] = []
        for err in exc.errors():
            loc = err.get("loc", ())
            path = ".".join(str(p) for p in loc) if loc else ""
            field = str(loc[-1]) if loc else "body"
            code = f"REQUEST_{field.upper()}_INVALID"
            details.append({"code": code, "path": path})
            if len(details) >= 20:
                break
        details.sort(key=lambda entry: (entry["path"], entry["code"]))
        failure = Failure.from_code(FailureCode.REQUEST_VALIDATION_ERROR, issues=tuple(details))
        body = _envelope(failure=failure, request_id=rid)
        if details:
            body["error"]["details"] = details
        response = JSONResponse(status_code=failure.http_status, content=body)
        response.headers["X-Request-ID"] = rid
        return response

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
