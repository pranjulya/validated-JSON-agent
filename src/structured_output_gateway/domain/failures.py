from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


class FailureCode(enum.StrEnum):
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    FORBIDDEN = "FORBIDDEN"
    REQUEST_VALIDATION_ERROR = "REQUEST_VALIDATION_ERROR"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    RATE_LIMITED_BY_GATEWAY = "RATE_LIMITED_BY_GATEWAY"
    SCHEMA_NOT_FOUND = "SCHEMA_NOT_FOUND"
    SCHEMA_VERSION_DISABLED = "SCHEMA_VERSION_DISABLED"
    PROVIDER_AUTH_ERROR = "PROVIDER_AUTH_ERROR"
    PROVIDER_BAD_REQUEST = "PROVIDER_BAD_REQUEST"
    PROVIDER_RATE_LIMIT = "PROVIDER_RATE_LIMIT"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_REFUSAL = "PROVIDER_REFUSAL"
    CONTENT_POLICY_ERROR = "CONTENT_POLICY_ERROR"
    JSON_PARSE_ERROR = "JSON_PARSE_ERROR"
    SCHEMA_VALIDATION_ERROR = "SCHEMA_VALIDATION_ERROR"
    BUSINESS_VALIDATION_ERROR = "BUSINESS_VALIDATION_ERROR"
    VALIDATION_RETRY_EXHAUSTED = "VALIDATION_RETRY_EXHAUSTED"
    PROVIDER_RETRY_EXHAUSTED = "PROVIDER_RETRY_EXHAUSTED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    PERSISTENCE_ERROR = "PERSISTENCE_ERROR"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class FailureLayer(enum.StrEnum):
    api = "api"
    registry = "registry"
    provider = "provider"
    policy = "policy"
    parsing = "parsing"
    validation = "validation"
    domain = "domain"
    orchestrator = "orchestrator"
    resilience = "resilience"
    infrastructure = "infrastructure"
    unknown = "unknown"


class RetryDomain(enum.StrEnum):
    never = "never"
    provider_retry = "provider_retry"
    validation_repair = "validation_repair"
    stop = "stop"


@dataclass(frozen=True, slots=True)
class FailureSpec:
    layer: FailureLayer
    retry_domain: RetryDomain
    http_status: int
    public_message: str
    envelope_retryable: bool


def _spec(
    layer: FailureLayer,
    retry_domain: RetryDomain,
    http_status: int,
    public_message: str,
    envelope_retryable: bool = False,
) -> FailureSpec:
    return FailureSpec(
        layer=layer,
        retry_domain=retry_domain,
        http_status=http_status,
        public_message=public_message,
        envelope_retryable=envelope_retryable,
    )


_CATALOG: dict[FailureCode, FailureSpec] = {
    FailureCode.AUTHENTICATION_FAILED: _spec(
        FailureLayer.api, RetryDomain.never, 401, "Authentication failed."
    ),
    FailureCode.FORBIDDEN: _spec(FailureLayer.api, RetryDomain.never, 403, "Access is forbidden."),
    FailureCode.REQUEST_VALIDATION_ERROR: _spec(
        FailureLayer.api, RetryDomain.never, 422, "The request is invalid."
    ),
    FailureCode.PAYLOAD_TOO_LARGE: _spec(
        FailureLayer.api, RetryDomain.never, 413, "The request payload is too large."
    ),
    FailureCode.RATE_LIMITED_BY_GATEWAY: _spec(
        FailureLayer.api,
        RetryDomain.never,
        429,
        "The gateway rate limit was exceeded.",
        True,
    ),
    FailureCode.SCHEMA_NOT_FOUND: _spec(
        FailureLayer.registry, RetryDomain.never, 404, "Schema not found."
    ),
    FailureCode.SCHEMA_VERSION_DISABLED: _spec(
        FailureLayer.registry, RetryDomain.never, 409, "Schema version is disabled."
    ),
    FailureCode.PROVIDER_AUTH_ERROR: _spec(
        FailureLayer.provider, RetryDomain.never, 502, "Provider authentication failed."
    ),
    FailureCode.PROVIDER_BAD_REQUEST: _spec(
        FailureLayer.provider, RetryDomain.never, 502, "The provider rejected the request."
    ),
    FailureCode.PROVIDER_RATE_LIMIT: _spec(
        FailureLayer.provider,
        RetryDomain.provider_retry,
        503,
        "The provider rate limit was exceeded.",
        True,
    ),
    FailureCode.PROVIDER_TIMEOUT: _spec(
        FailureLayer.provider,
        RetryDomain.provider_retry,
        504,
        "The provider request timed out.",
        True,
    ),
    FailureCode.PROVIDER_UNAVAILABLE: _spec(
        FailureLayer.provider,
        RetryDomain.provider_retry,
        503,
        "The provider is unavailable.",
        True,
    ),
    FailureCode.PROVIDER_REFUSAL: _spec(
        FailureLayer.provider, RetryDomain.never, 422, "The provider refused the request."
    ),
    FailureCode.CONTENT_POLICY_ERROR: _spec(
        FailureLayer.policy,
        RetryDomain.never,
        422,
        "The request was blocked by content policy.",
    ),
    FailureCode.JSON_PARSE_ERROR: _spec(
        FailureLayer.parsing,
        RetryDomain.validation_repair,
        422,
        "The provider output was not valid JSON.",
    ),
    FailureCode.SCHEMA_VALIDATION_ERROR: _spec(
        FailureLayer.validation,
        RetryDomain.validation_repair,
        422,
        "The provider output did not match the requested schema.",
    ),
    FailureCode.BUSINESS_VALIDATION_ERROR: _spec(
        FailureLayer.domain,
        RetryDomain.validation_repair,
        422,
        "The provider output violated business rules.",
    ),
    FailureCode.VALIDATION_RETRY_EXHAUSTED: _spec(
        FailureLayer.orchestrator,
        RetryDomain.stop,
        422,
        "The service could not produce trusted output for the requested schema.",
    ),
    FailureCode.PROVIDER_RETRY_EXHAUSTED: _spec(
        FailureLayer.resilience,
        RetryDomain.stop,
        503,
        "The provider retry budget was exhausted.",
    ),
    FailureCode.DEADLINE_EXCEEDED: _spec(
        FailureLayer.orchestrator,
        RetryDomain.stop,
        504,
        "The request deadline was exceeded.",
    ),
    FailureCode.PERSISTENCE_ERROR: _spec(
        FailureLayer.infrastructure,
        RetryDomain.never,
        503,
        "The request could not be recorded safely.",
    ),
    FailureCode.IDEMPOTENCY_CONFLICT: _spec(
        FailureLayer.api,
        RetryDomain.never,
        409,
        "Idempotency key reused with a different request.",
    ),
    FailureCode.INTERNAL_ERROR: _spec(
        FailureLayer.unknown, RetryDomain.never, 500, "An internal error occurred."
    ),
}

CATALOG: Mapping[FailureCode, FailureSpec] = MappingProxyType(_CATALOG)


@dataclass(frozen=True, slots=True)
class Failure:
    code: FailureCode
    layer: FailureLayer
    retry_domain: RetryDomain
    http_status: int
    public_message: str
    envelope_retryable: bool
    cause_code: FailureCode | None = None
    issues: tuple[object, ...] = ()

    @classmethod
    def from_code(
        cls,
        code: FailureCode,
        *,
        cause_code: FailureCode | None = None,
        issues: tuple[object, ...] = (),
        retry_domain: RetryDomain | None = None,
    ) -> Failure:
        spec = CATALOG[code]
        http_status = spec.http_status
        if (
            code is FailureCode.PROVIDER_RETRY_EXHAUSTED
            and cause_code is FailureCode.PROVIDER_TIMEOUT
        ):
            http_status = 504
        return cls(
            code=code,
            layer=spec.layer,
            retry_domain=retry_domain or spec.retry_domain,
            http_status=http_status,
            public_message=spec.public_message,
            envelope_retryable=spec.envelope_retryable,
            cause_code=cause_code,
            issues=issues,
        )
