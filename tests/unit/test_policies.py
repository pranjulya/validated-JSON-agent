"""Unit tests for RetryBudget, NoProgressDetector, and RetryPolicy."""

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.policies import NoProgressDetector, RetryBudget, RetryPolicy
from structured_output_gateway.domain.types import RetryDisposition, ValidationIssue


def test_retry_budget_limits() -> None:
    budget = RetryBudget(max_logical_attempts=2, max_validation_repairs=1)

    assert budget.can_validation_repair()
    budget.record_logical_attempt()
    budget.record_validation_repair()

    assert not budget.can_validation_repair()


def test_no_progress_detector_halts_on_duplicate_signature() -> None:
    detector = NoProgressDetector()
    data = {"name": "Alice", "age": -5}
    issues = [ValidationIssue(code="AGE_NEGATIVE", path="age")]

    # 1st attempt: new signature
    ok1 = detector.check_and_record(data, "", issues)
    assert ok1 is True

    # 2nd attempt with identical output + issue: repeated signature
    ok2 = detector.check_and_record(data, "", issues)
    assert ok2 is False


def test_retry_policy_stops_when_no_progress() -> None:
    budget = RetryBudget()
    issues = [ValidationIssue(code="ERROR_A", repairable=True)]

    disposition = RetryPolicy.decide(
        failure_code=FailureCode.SCHEMA_VALIDATION_ERROR,
        budget=budget,
        issues=issues,
        progress_made=False,
    )
    assert disposition == RetryDisposition.STOP


def test_retry_policy_allows_repair_when_repairable_and_budget_remains() -> None:
    budget = RetryBudget()
    issues = [ValidationIssue(code="ERROR_A", repairable=True)]

    disposition = RetryPolicy.decide(
        failure_code=FailureCode.SCHEMA_VALIDATION_ERROR,
        budget=budget,
        issues=issues,
        progress_made=True,
    )
    assert disposition == RetryDisposition.VALIDATION_REPAIR
