"""Failure taxonomy, error codes, and exception classes for the gateway."""

from enum import StrEnum
from typing import Any

from structured_output_gateway.domain.types import RetryDisposition, ValidationIssue


class FailureCode(StrEnum):
    """Stable failure taxonomy codes."""

    # API & Edge Layer
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    FORBIDDEN = "FORBIDDEN"
    REQUEST_VALIDATION_ERROR = "REQUEST_VALIDATION_ERROR"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    RATE_LIMITED_BY_GATEWAY = "RATE_LIMITED_BY_GATEWAY"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"

    # Schema Registry Layer
    SCHEMA_NOT_FOUND = "SCHEMA_NOT_FOUND"
    SCHEMA_VERSION_DISABLED = "SCHEMA_VERSION_DISABLED"

    # Provider Adapter Layer
    PROVIDER_AUTH_ERROR = "PROVIDER_AUTH_ERROR"
    PROVIDER_BAD_REQUEST = "PROVIDER_BAD_REQUEST"
    PROVIDER_RATE_LIMIT = "PROVIDER_RATE_LIMIT"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_REFUSAL = "PROVIDER_REFUSAL"
    CONTENT_POLICY_ERROR = "CONTENT_POLICY_ERROR"

    # Parsing and Validation Pipeline
    JSON_PARSE_ERROR = "JSON_PARSE_ERROR"
    SCHEMA_VALIDATION_ERROR = "SCHEMA_VALIDATION_ERROR"
    BUSINESS_VALIDATION_ERROR = "BUSINESS_VALIDATION_ERROR"

    # Orchestrator Terminal Codes
    VALIDATION_RETRY_EXHAUSTED = "VALIDATION_RETRY_EXHAUSTED"
    PROVIDER_RETRY_EXHAUSTED = "PROVIDER_RETRY_EXHAUSTED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    PERSISTENCE_ERROR = "PERSISTENCE_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


FAILURE_HTTP_STATUS: dict[FailureCode, int] = {
    FailureCode.AUTHENTICATION_FAILED: 401,
    FailureCode.FORBIDDEN: 403,
    FailureCode.REQUEST_VALIDATION_ERROR: 422,
    FailureCode.PAYLOAD_TOO_LARGE: 413,
    FailureCode.RATE_LIMITED_BY_GATEWAY: 429,
    FailureCode.IDEMPOTENCY_CONFLICT: 409,
    FailureCode.SCHEMA_NOT_FOUND: 404,
    FailureCode.SCHEMA_VERSION_DISABLED: 409,
    FailureCode.PROVIDER_AUTH_ERROR: 502,
    FailureCode.PROVIDER_BAD_REQUEST: 502,
    FailureCode.PROVIDER_RATE_LIMIT: 503,
    FailureCode.PROVIDER_TIMEOUT: 504,
    FailureCode.PROVIDER_UNAVAILABLE: 503,
    FailureCode.PROVIDER_REFUSAL: 422,
    FailureCode.CONTENT_POLICY_ERROR: 422,
    FailureCode.JSON_PARSE_ERROR: 422,
    FailureCode.SCHEMA_VALIDATION_ERROR: 422,
    FailureCode.BUSINESS_VALIDATION_ERROR: 422,
    FailureCode.VALIDATION_RETRY_EXHAUSTED: 422,
    FailureCode.PROVIDER_RETRY_EXHAUSTED: 503,
    FailureCode.DEADLINE_EXCEEDED: 504,
    FailureCode.PERSISTENCE_ERROR: 503,
    FailureCode.INTERNAL_ERROR: 500,
}

FAILURE_DISPOSITIONS: dict[FailureCode, RetryDisposition] = {
    FailureCode.AUTHENTICATION_FAILED: RetryDisposition.STOP,
    FailureCode.FORBIDDEN: RetryDisposition.STOP,
    FailureCode.REQUEST_VALIDATION_ERROR: RetryDisposition.STOP,
    FailureCode.PAYLOAD_TOO_LARGE: RetryDisposition.STOP,
    FailureCode.RATE_LIMITED_BY_GATEWAY: RetryDisposition.STOP,
    FailureCode.IDEMPOTENCY_CONFLICT: RetryDisposition.STOP,
    FailureCode.SCHEMA_NOT_FOUND: RetryDisposition.STOP,
    FailureCode.SCHEMA_VERSION_DISABLED: RetryDisposition.STOP,
    FailureCode.PROVIDER_AUTH_ERROR: RetryDisposition.STOP,
    FailureCode.PROVIDER_BAD_REQUEST: RetryDisposition.STOP,
    FailureCode.PROVIDER_RATE_LIMIT: RetryDisposition.PROVIDER_RETRY,
    FailureCode.PROVIDER_TIMEOUT: RetryDisposition.PROVIDER_RETRY,
    FailureCode.PROVIDER_UNAVAILABLE: RetryDisposition.PROVIDER_RETRY,
    FailureCode.PROVIDER_REFUSAL: RetryDisposition.STOP,
    FailureCode.CONTENT_POLICY_ERROR: RetryDisposition.STOP,
    FailureCode.JSON_PARSE_ERROR: RetryDisposition.VALIDATION_REPAIR,
    FailureCode.SCHEMA_VALIDATION_ERROR: RetryDisposition.VALIDATION_REPAIR,
    FailureCode.BUSINESS_VALIDATION_ERROR: RetryDisposition.VALIDATION_REPAIR,
    FailureCode.VALIDATION_RETRY_EXHAUSTED: RetryDisposition.STOP,
    FailureCode.PROVIDER_RETRY_EXHAUSTED: RetryDisposition.STOP,
    FailureCode.DEADLINE_EXCEEDED: RetryDisposition.STOP,
    FailureCode.PERSISTENCE_ERROR: RetryDisposition.STOP,
    FailureCode.INTERNAL_ERROR: RetryDisposition.STOP,
}

DEFAULT_ERROR_MESSAGES: dict[FailureCode, str] = {
    FailureCode.AUTHENTICATION_FAILED: "Invalid or missing Bearer API key.",
    FailureCode.FORBIDDEN: "Client is not authorized to access this schema or resource.",
    FailureCode.REQUEST_VALIDATION_ERROR: "The request payload failed structural validation.",
    FailureCode.PAYLOAD_TOO_LARGE: "The input payload exceeds the maximum allowed size.",
    FailureCode.RATE_LIMITED_BY_GATEWAY: "Rate limit exceeded. Please retry later.",
    FailureCode.IDEMPOTENCY_CONFLICT: "Idempotency key was reused with different request parameters.",
    FailureCode.SCHEMA_NOT_FOUND: "The requested schema name or version does not exist.",
    FailureCode.SCHEMA_VERSION_DISABLED: "The requested schema version is disabled and cannot be called.",
    FailureCode.PROVIDER_AUTH_ERROR: "Provider authentication failure.",
    FailureCode.PROVIDER_BAD_REQUEST: "Provider rejected the request configuration.",
    FailureCode.PROVIDER_RATE_LIMIT: "Upstream model provider is rate-limiting requests.",
    FailureCode.PROVIDER_TIMEOUT: "Upstream model provider timed out.",
    FailureCode.PROVIDER_UNAVAILABLE: "Upstream model provider is temporarily unavailable.",
    FailureCode.PROVIDER_REFUSAL: "The model refused to process the request due to policy or safety constraints.",
    FailureCode.CONTENT_POLICY_ERROR: "The request or response violated content safety policies.",
    FailureCode.JSON_PARSE_ERROR: "The model response could not be parsed as valid JSON.",
    FailureCode.SCHEMA_VALIDATION_ERROR: "The model output violated schema constraints.",
    FailureCode.BUSINESS_VALIDATION_ERROR: "The model output violated domain business rules.",
    FailureCode.VALIDATION_RETRY_EXHAUSTED: "The service could not produce trusted output matching the requested schema and business rules.",
    FailureCode.PROVIDER_RETRY_EXHAUSTED: "Upstream provider was unreachable after retry attempts.",
    FailureCode.DEADLINE_EXCEEDED: "The request exceeded the allotted wall-clock execution deadline.",
    FailureCode.PERSISTENCE_ERROR: "A critical persistence error occurred. Output not released.",
    FailureCode.INTERNAL_ERROR: "An internal server error occurred.",
}


class GatewayError(Exception):
    """Base exception for all domain and application errors."""

    def __init__(
        self,
        code: FailureCode,
        message: str | None = None,
        details: list[ValidationIssue] | None = None,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        self.code = code
        self.message = message or DEFAULT_ERROR_MESSAGES.get(code, "An error occurred.")
        self.details = details or []
        self.status_code = status_code or FAILURE_HTTP_STATUS.get(code, 500)
        self.retryable = retryable
        super().__init__(self.message)

    def to_public_envelope(self, request_id: str) -> dict[str, Any]:
        """Convert into standard public error envelope (max 20 safe details)."""
        safe_details = [issue.to_safe_dict() for issue in self.details[:20]]
        return {
            "error": {
                "code": self.code.value,
                "message": self.message,
                "request_id": request_id,
                "retryable": self.retryable,
                "details": safe_details,
            }
        }
