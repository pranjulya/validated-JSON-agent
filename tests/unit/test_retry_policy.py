from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest

from structured_output_gateway.domain.failures import CATALOG, Failure, FailureCode, RetryDomain
from structured_output_gateway.domain.policies import RetryAction, RetryBudget, RetryPolicy

T0 = datetime(2026, 8, 24, 10, 0, tzinfo=UTC)


def _budget(**overrides: object) -> RetryBudget:
    values: dict[str, object] = {"deadline": T0 + timedelta(seconds=60)}
    values.update(overrides)
    return RetryBudget(**values)  # type: ignore[arg-type]


def test_retry_budget_defaults_match_plan() -> None:
    budget = _budget()
    assert budget.validation_repairs_remaining == 2
    assert budget.provider_retries_remaining == 2
    assert budget.provider_calls_remaining == 5
    assert budget.logical_attempts_remaining == 3
    assert budget.persist_retries_remaining == 3


def test_retry_budget_is_frozen() -> None:
    budget = _budget()
    with pytest.raises(FrozenInstanceError):
        budget.provider_calls_remaining = 4  # type: ignore[misc]


def test_provider_call_returns_new_budget_and_optionally_consumes_retry() -> None:
    original = _budget()
    initial_call = original.with_provider_call()
    retry_call = initial_call.with_provider_call(is_retry=True)
    assert original.provider_calls_remaining == 5
    assert original.provider_retries_remaining == 2
    assert initial_call.provider_calls_remaining == 4
    assert initial_call.provider_retries_remaining == 2
    assert retry_call.provider_calls_remaining == 3
    assert retry_call.provider_retries_remaining == 1


def test_validation_repair_returns_new_budget_and_consumes_logical_attempt() -> None:
    original = _budget()
    consumed = original.with_validation_repair()
    assert original.validation_repairs_remaining == 2
    assert original.logical_attempts_remaining == 3
    assert consumed.validation_repairs_remaining == 1
    assert consumed.logical_attempts_remaining == 2


@pytest.mark.parametrize(
    "budget",
    [
        _budget(provider_calls_remaining=0),
        _budget(provider_retries_remaining=0),
    ],
)
def test_consuming_exhausted_provider_budget_is_rejected(budget: RetryBudget) -> None:
    with pytest.raises(ValueError, match="provider"):
        budget.with_provider_call(is_retry=True)


@pytest.mark.parametrize(
    "budget",
    [
        _budget(validation_repairs_remaining=0),
        _budget(logical_attempts_remaining=1),
    ],
)
def test_consuming_exhausted_validation_budget_is_rejected(budget: RetryBudget) -> None:
    with pytest.raises(ValueError, match="validation"):
        budget.with_validation_repair()


def test_budget_rejects_naive_deadline() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        RetryBudget(deadline=datetime(2026, 8, 24, 10, 0))


@pytest.mark.parametrize(
    "code",
    [
        FailureCode.AUTHENTICATION_FAILED,
        FailureCode.PROVIDER_AUTH_ERROR,
        FailureCode.PROVIDER_REFUSAL,
        FailureCode.PERSISTENCE_ERROR,
        FailureCode.INTERNAL_ERROR,
        FailureCode.DEADLINE_EXCEEDED,
        FailureCode.VALIDATION_RETRY_EXHAUSTED,
    ],
)
def test_never_and_stop_domains_stop(code: FailureCode) -> None:
    assert RetryPolicy.decide(Failure.from_code(code), _budget(), T0) is RetryAction.stop


@pytest.mark.parametrize(
    "code",
    [
        FailureCode.PROVIDER_RATE_LIMIT,
        FailureCode.PROVIDER_TIMEOUT,
        FailureCode.PROVIDER_UNAVAILABLE,
    ],
)
def test_provider_retry_domain_retries_with_full_budget(code: FailureCode) -> None:
    action = RetryPolicy.decide(Failure.from_code(code), _budget(), T0)
    assert action is RetryAction.provider_retry


@pytest.mark.parametrize(
    "budget",
    [
        _budget(provider_calls_remaining=0),
        _budget(provider_retries_remaining=0),
    ],
)
def test_provider_retry_stops_when_either_budget_is_exhausted(budget: RetryBudget) -> None:
    failure = Failure.from_code(FailureCode.PROVIDER_TIMEOUT)
    assert RetryPolicy.decide(failure, budget, T0) is RetryAction.stop


@pytest.mark.parametrize(
    "code",
    [
        FailureCode.JSON_PARSE_ERROR,
        FailureCode.SCHEMA_VALIDATION_ERROR,
        FailureCode.BUSINESS_VALIDATION_ERROR,
    ],
)
def test_validation_domain_repairs_with_full_budget(code: FailureCode) -> None:
    action = RetryPolicy.decide(Failure.from_code(code), _budget(), T0)
    assert action is RetryAction.validation_repair


@pytest.mark.parametrize(
    "budget",
    [
        _budget(validation_repairs_remaining=0),
        _budget(logical_attempts_remaining=1),
    ],
)
def test_validation_repair_stops_when_either_budget_is_exhausted(budget: RetryBudget) -> None:
    failure = Failure.from_code(FailureCode.JSON_PARSE_ERROR)
    assert RetryPolicy.decide(failure, budget, T0) is RetryAction.stop


@pytest.mark.parametrize("now", [T0 + timedelta(seconds=60), T0 + timedelta(seconds=61)])
def test_deadline_stops_every_retry_domain(now: datetime) -> None:
    for code in (FailureCode.PROVIDER_TIMEOUT, FailureCode.JSON_PARSE_ERROR):
        assert RetryPolicy.decide(Failure.from_code(code), _budget(), now) is RetryAction.stop


@pytest.mark.parametrize("code", CATALOG)
def test_every_catalog_code_has_a_budgeted_and_deadline_decision(code: FailureCode) -> None:
    failure = Failure.from_code(code)
    expected = {
        RetryDomain.never: RetryAction.stop,
        RetryDomain.stop: RetryAction.stop,
        RetryDomain.provider_retry: RetryAction.provider_retry,
        RetryDomain.validation_repair: RetryAction.validation_repair,
    }[failure.retry_domain]
    assert RetryPolicy.decide(failure, _budget(), T0) is expected
    exhausted_budget = {
        RetryDomain.never: _budget(provider_calls_remaining=0, validation_repairs_remaining=0),
        RetryDomain.stop: _budget(provider_calls_remaining=0, validation_repairs_remaining=0),
        RetryDomain.provider_retry: _budget(provider_calls_remaining=0),
        RetryDomain.validation_repair: _budget(validation_repairs_remaining=0),
    }[failure.retry_domain]
    assert RetryPolicy.decide(failure, exhausted_budget, T0) is RetryAction.stop
    assert RetryPolicy.decide(failure, _budget(), T0 + timedelta(seconds=60)) is RetryAction.stop
