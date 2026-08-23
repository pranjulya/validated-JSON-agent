from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from structured_output_gateway.domain.failures import (
    CATALOG,
    Failure,
    FailureCode,
    FailureLayer,
    RetryDomain,
)

EXPECTED = {
    FailureCode.AUTHENTICATION_FAILED: (FailureLayer.api, RetryDomain.never, 401, False),
    FailureCode.FORBIDDEN: (FailureLayer.api, RetryDomain.never, 403, False),
    FailureCode.REQUEST_VALIDATION_ERROR: (FailureLayer.api, RetryDomain.never, 422, False),
    FailureCode.PAYLOAD_TOO_LARGE: (FailureLayer.api, RetryDomain.never, 413, False),
    FailureCode.RATE_LIMITED_BY_GATEWAY: (FailureLayer.api, RetryDomain.never, 429, True),
    FailureCode.SCHEMA_NOT_FOUND: (FailureLayer.registry, RetryDomain.never, 404, False),
    FailureCode.SCHEMA_VERSION_DISABLED: (
        FailureLayer.registry,
        RetryDomain.never,
        409,
        False,
    ),
    FailureCode.PROVIDER_AUTH_ERROR: (FailureLayer.provider, RetryDomain.never, 502, False),
    FailureCode.PROVIDER_BAD_REQUEST: (FailureLayer.provider, RetryDomain.never, 502, False),
    FailureCode.PROVIDER_RATE_LIMIT: (
        FailureLayer.provider,
        RetryDomain.provider_retry,
        503,
        True,
    ),
    FailureCode.PROVIDER_TIMEOUT: (
        FailureLayer.provider,
        RetryDomain.provider_retry,
        504,
        True,
    ),
    FailureCode.PROVIDER_UNAVAILABLE: (
        FailureLayer.provider,
        RetryDomain.provider_retry,
        503,
        True,
    ),
    FailureCode.PROVIDER_REFUSAL: (FailureLayer.provider, RetryDomain.never, 422, False),
    FailureCode.CONTENT_POLICY_ERROR: (FailureLayer.policy, RetryDomain.never, 422, False),
    FailureCode.JSON_PARSE_ERROR: (
        FailureLayer.parsing,
        RetryDomain.validation_repair,
        422,
        False,
    ),
    FailureCode.SCHEMA_VALIDATION_ERROR: (
        FailureLayer.validation,
        RetryDomain.validation_repair,
        422,
        False,
    ),
    FailureCode.BUSINESS_VALIDATION_ERROR: (
        FailureLayer.domain,
        RetryDomain.validation_repair,
        422,
        False,
    ),
    FailureCode.VALIDATION_RETRY_EXHAUSTED: (
        FailureLayer.orchestrator,
        RetryDomain.stop,
        422,
        False,
    ),
    FailureCode.PROVIDER_RETRY_EXHAUSTED: (
        FailureLayer.resilience,
        RetryDomain.stop,
        503,
        False,
    ),
    FailureCode.DEADLINE_EXCEEDED: (
        FailureLayer.orchestrator,
        RetryDomain.stop,
        504,
        False,
    ),
    FailureCode.PERSISTENCE_ERROR: (
        FailureLayer.infrastructure,
        RetryDomain.never,
        503,
        False,
    ),
    FailureCode.INTERNAL_ERROR: (FailureLayer.unknown, RetryDomain.never, 500, False),
}


def test_catalog_contains_exactly_the_plan_codes() -> None:
    assert set(FailureCode) == set(EXPECTED)
    assert set(CATALOG) == set(EXPECTED)


@pytest.mark.parametrize(("code", "expected"), EXPECTED.items())
def test_catalog_metadata_matches_plan(
    code: FailureCode,
    expected: tuple[FailureLayer, RetryDomain, int, bool],
) -> None:
    spec = CATALOG[code]
    assert (spec.layer, spec.retry_domain, spec.http_status, spec.envelope_retryable) == expected
    assert 1 <= len(spec.public_message) <= 200
    assert "{" not in spec.public_message
    assert "}" not in spec.public_message


def test_internal_error_message_is_stable_and_safe() -> None:
    assert CATALOG[FailureCode.INTERNAL_ERROR].public_message == "An internal error occurred."


def test_failure_from_code_copies_catalog_metadata() -> None:
    failure = Failure.from_code(FailureCode.PROVIDER_TIMEOUT)
    spec = CATALOG[FailureCode.PROVIDER_TIMEOUT]
    assert failure.code is FailureCode.PROVIDER_TIMEOUT
    assert failure.layer is spec.layer
    assert failure.retry_domain is spec.retry_domain
    assert failure.http_status == spec.http_status
    assert failure.public_message == spec.public_message
    assert failure.envelope_retryable is spec.envelope_retryable
    assert failure.cause_code is None
    assert failure.issues == ()


def test_failure_is_frozen() -> None:
    failure = Failure.from_code(FailureCode.INTERNAL_ERROR)
    with pytest.raises(FrozenInstanceError):
        failure.http_status = 418  # type: ignore[misc]


@pytest.mark.parametrize(
    ("cause", "expected_status"),
    [
        (FailureCode.PROVIDER_TIMEOUT, 504),
        (FailureCode.PROVIDER_RATE_LIMIT, 503),
        (FailureCode.PROVIDER_UNAVAILABLE, 503),
        (None, 503),
    ],
)
def test_provider_retry_exhausted_http_depends_on_cause(
    cause: FailureCode | None,
    expected_status: int,
) -> None:
    failure = Failure.from_code(FailureCode.PROVIDER_RETRY_EXHAUSTED, cause_code=cause)
    assert failure.http_status == expected_status
    assert failure.cause_code is cause
