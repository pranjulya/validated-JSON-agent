"""Exception handlers translating domain errors into stable JSON error envelopes."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.types import ValidationIssue


async def gateway_error_handler(request: Request, exc: GatewayError) -> JSONResponse:
    """Handle explicit GatewayError exceptions."""
    request_id = getattr(request.state, "request_id", "req_unknown")
    envelope = exc.to_public_envelope(request_id)
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope,
        headers={"X-Request-ID": request_id},
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handle FastAPI / Pydantic request structure validation errors."""
    request_id = getattr(request.state, "request_id", "req_unknown")
    issues: list[ValidationIssue] = []

    for err in exc.errors():
        loc_str = ".".join(str(elem) for elem in err["loc"])
        issues.append(
            ValidationIssue(
                code="REQUEST_FIELD_INVALID",
                path=loc_str,
                message=err["msg"],
                repairable=False,
                layer="API",
            )
        )

    gateway_err = GatewayError(
        code=FailureCode.REQUEST_VALIDATION_ERROR,
        message="Request body failed validation.",
        details=issues,
        status_code=422,
    )
    return JSONResponse(
        status_code=gateway_err.status_code,
        content=gateway_err.to_public_envelope(request_id),
        headers={"X-Request-ID": request_id},
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle unexpected internal exceptions safely without leaking details."""
    request_id = getattr(request.state, "request_id", "req_unknown")
    gateway_err = GatewayError(
        code=FailureCode.INTERNAL_ERROR,
        message="An internal server error occurred.",
        status_code=500,
    )
    return JSONResponse(
        status_code=500,
        content=gateway_err.to_public_envelope(request_id),
        headers={"X-Request-ID": request_id},
    )
