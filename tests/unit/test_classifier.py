from __future__ import annotations

import pytest

from structured_output_gateway.domain.classifier import (
    AuthFailed,
    BusinessInvalid,
    DeadlineExceeded,
    ExhaustedFailure,
    FailureClassifier,
    ParseFailed,
    PersistenceFailed,
    SchemaInvalid,
)
from structured_output_gateway.domain.failures import FailureCode, RetryDomain
from structured_output_gateway.domain.registry import SchemaNotFound, SchemaVersionDisabled
from structured_output_gateway.domain.validation import ValidationIssue
from structured_output_gateway.ports.provider import ProviderError, ProviderErrorKind
from structured_output_gateway.ports.repository import PersistenceFailed as RepoPersistenceFailed


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (SchemaNotFound("missing"), FailureCode.SCHEMA_NOT_FOUND),
        (SchemaVersionDisabled("disabled"), FailureCode.SCHEMA_VERSION_DISABLED),
        (ProviderError(ProviderErrorKind.rate_limit), FailureCode.PROVIDER_RATE_LIMIT),
        (ProviderError(ProviderErrorKind.timeout), FailureCode.PROVIDER_TIMEOUT),
        (ProviderError(ProviderErrorKind.unavailable), FailureCode.PROVIDER_UNAVAILABLE),
        (ProviderError(ProviderErrorKind.auth), FailureCode.PROVIDER_AUTH_ERROR),
        (ProviderError(ProviderErrorKind.bad_request), FailureCode.PROVIDER_BAD_REQUEST),
        (ProviderError(ProviderErrorKind.refusal), FailureCode.PROVIDER_REFUSAL),
        (ProviderError(ProviderErrorKind.content_policy), FailureCode.CONTENT_POLICY_ERROR),
        (ProviderError(ProviderErrorKind.unknown), FailureCode.INTERNAL_ERROR),
        (ParseFailed(), FailureCode.JSON_PARSE_ERROR),
        (SchemaInvalid(), FailureCode.SCHEMA_VALIDATION_ERROR),
        (DeadlineExceeded(), FailureCode.DEADLINE_EXCEEDED),
        (PersistenceFailed(), FailureCode.PERSISTENCE_ERROR),
        (AuthFailed(), FailureCode.AUTHENTICATION_FAILED),
    ],
)
def test_classifier_maps_typed_inputs(source: object, expected: FailureCode) -> None:
    assert FailureClassifier.classify(source).code is expected


def _issue(*, repairable: bool) -> ValidationIssue:
    return ValidationIssue(
        code="INVOICE_TOTAL_MISMATCH",
        path="total",
        message="Total mismatch.",
        repairable=repairable,
    )


def test_business_invalid_with_any_repairable_issue_allows_validation_repair() -> None:
    issues = (_issue(repairable=False), _issue(repairable=True))
    failure = FailureClassifier.classify(BusinessInvalid(issues))
    assert failure.code is FailureCode.BUSINESS_VALIDATION_ERROR
    assert failure.retry_domain is RetryDomain.validation_repair
    assert failure.issues == issues


def test_business_invalid_with_only_nonrepairable_issues_never_retries() -> None:
    issues = (_issue(repairable=False),)
    failure = FailureClassifier.classify(BusinessInvalid(issues))
    assert failure.code is FailureCode.BUSINESS_VALIDATION_ERROR
    assert failure.retry_domain is RetryDomain.never
    assert failure.issues == issues


def test_empty_business_invalid_is_rejected_as_programming_error() -> None:
    with pytest.raises(ValueError, match="at least one issue"):
        FailureClassifier.classify(BusinessInvalid(()))


def test_classifier_never_uses_error_message_substrings() -> None:
    source = ProviderError(ProviderErrorKind.auth, detail="timeout unavailable rate limit")
    assert FailureClassifier.classify(source).code is FailureCode.PROVIDER_AUTH_ERROR


def test_classifier_maps_repository_persistence_failed() -> None:
    failure = FailureClassifier.classify(RepoPersistenceFailed("database unavailable"))
    assert failure.code is FailureCode.PERSISTENCE_ERROR
    assert "database" not in failure.public_message


def test_unknown_exception_is_internal_without_message_leak() -> None:
    failure = FailureClassifier.classify(RuntimeError("division by zero secret"))
    assert failure.code is FailureCode.INTERNAL_ERROR
    assert "division by zero" not in failure.public_message
    assert "secret" not in failure.public_message


@pytest.mark.parametrize(
    ("code", "cause"),
    [
        (FailureCode.VALIDATION_RETRY_EXHAUSTED, FailureCode.SCHEMA_VALIDATION_ERROR),
        (FailureCode.PROVIDER_RETRY_EXHAUSTED, FailureCode.PROVIDER_TIMEOUT),
    ],
)
def test_exhausted_failure_retains_concrete_cause(
    code: FailureCode,
    cause: FailureCode,
) -> None:
    failure = FailureClassifier.classify(ExhaustedFailure(code=code, cause_code=cause))
    assert failure.code is code
    assert failure.cause_code is cause
