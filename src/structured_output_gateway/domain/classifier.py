from __future__ import annotations

from dataclasses import dataclass

from structured_output_gateway.domain.failures import (
    Failure,
    FailureCode,
    RetryDomain,
)
from structured_output_gateway.domain.parsing import ParseFailed
from structured_output_gateway.domain.registry import SchemaNotFound, SchemaVersionDisabled
from structured_output_gateway.domain.validation import SchemaRepairIssue, ValidationIssue
from structured_output_gateway.ports.provider import ProviderError, ProviderErrorKind
from structured_output_gateway.ports.repository import PersistenceFailed as RepoPersistenceFailed

__all__ = [
    "AuthFailed",
    "BusinessInvalid",
    "DeadlineExceeded",
    "ExhaustedFailure",
    "FailureClassifier",
    "ParseFailed",
    "PersistenceFailed",
    "SchemaInvalid",
]


@dataclass(frozen=True)
class SchemaInvalid(Exception):
    issues: tuple[SchemaRepairIssue, ...] = ()


@dataclass(frozen=True)
class BusinessInvalid(Exception):
    issues: tuple[ValidationIssue, ...]


class DeadlineExceeded(Exception):
    pass


class PersistenceFailed(Exception):
    pass


class AuthFailed(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ExhaustedFailure:
    code: FailureCode
    cause_code: FailureCode

    def __post_init__(self) -> None:
        allowed = {
            FailureCode.VALIDATION_RETRY_EXHAUSTED,
            FailureCode.PROVIDER_RETRY_EXHAUSTED,
        }
        if self.code not in allowed:
            raise ValueError("exhausted failure requires an exhausted failure code")


_PROVIDER_CODES: dict[ProviderErrorKind, FailureCode] = {
    ProviderErrorKind.auth: FailureCode.PROVIDER_AUTH_ERROR,
    ProviderErrorKind.bad_request: FailureCode.PROVIDER_BAD_REQUEST,
    ProviderErrorKind.rate_limit: FailureCode.PROVIDER_RATE_LIMIT,
    ProviderErrorKind.timeout: FailureCode.PROVIDER_TIMEOUT,
    ProviderErrorKind.unavailable: FailureCode.PROVIDER_UNAVAILABLE,
    ProviderErrorKind.refusal: FailureCode.PROVIDER_REFUSAL,
    ProviderErrorKind.content_policy: FailureCode.CONTENT_POLICY_ERROR,
    ProviderErrorKind.unknown: FailureCode.INTERNAL_ERROR,
}


class FailureClassifier:
    @staticmethod
    def classify(source: object) -> Failure:
        if isinstance(source, SchemaNotFound):
            return Failure.from_code(FailureCode.SCHEMA_NOT_FOUND)
        if isinstance(source, SchemaVersionDisabled):
            return Failure.from_code(FailureCode.SCHEMA_VERSION_DISABLED)
        if isinstance(source, ProviderError):
            return Failure.from_code(_PROVIDER_CODES[source.kind])
        if isinstance(source, ParseFailed):
            return Failure.from_code(FailureCode.JSON_PARSE_ERROR)
        if isinstance(source, SchemaInvalid):
            return Failure.from_code(
                FailureCode.SCHEMA_VALIDATION_ERROR,
                issues=source.issues,
            )
        if isinstance(source, BusinessInvalid):
            if not source.issues:
                raise ValueError("business failure requires at least one issue")
            retry_domain = (
                RetryDomain.validation_repair
                if any(issue.repairable for issue in source.issues)
                else RetryDomain.never
            )
            return Failure.from_code(
                FailureCode.BUSINESS_VALIDATION_ERROR,
                issues=source.issues,
                retry_domain=retry_domain,
            )
        if isinstance(source, DeadlineExceeded):
            return Failure.from_code(FailureCode.DEADLINE_EXCEEDED)
        if isinstance(source, (PersistenceFailed, RepoPersistenceFailed)):
            return Failure.from_code(FailureCode.PERSISTENCE_ERROR)
        if isinstance(source, AuthFailed):
            return Failure.from_code(FailureCode.AUTHENTICATION_FAILED)
        if isinstance(source, ExhaustedFailure):
            return Failure.from_code(source.code, cause_code=source.cause_code)
        return Failure.from_code(FailureCode.INTERNAL_ERROR)
