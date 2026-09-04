"""Retry, repair, and budget enforcement policies."""

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

from structured_output_gateway.domain.failures import FAILURE_DISPOSITIONS, FailureCode
from structured_output_gateway.domain.types import RetryDisposition, ValidationIssue


@dataclass
class RetryBudget:
    """Budgets and bounds for a single gateway generation request."""

    max_logical_attempts: int = 3
    max_validation_repairs: int = 2
    max_provider_retries_per_transient: int = 2
    max_total_provider_calls: int = 5
    deadline_seconds: float = 60.0
    start_time: float = 0.0

    logical_attempts_used: int = 0
    validation_repairs_used: int = 0
    provider_calls_used: int = 0
    consecutive_provider_retries: int = 0

    def __post_init__(self) -> None:
        if self.start_time <= 0:
            self.start_time = time.monotonic()

    @property
    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.start_time

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline_seconds - self.elapsed_seconds)

    @property
    def is_deadline_exceeded(self) -> bool:
        return self.remaining_seconds <= 0.0

    def can_make_provider_call(self) -> bool:
        if self.is_deadline_exceeded:
            return False
        return self.provider_calls_used < self.max_total_provider_calls

    def can_validation_repair(self) -> bool:
        if self.is_deadline_exceeded:
            return False
        if self.validation_repairs_used >= self.max_validation_repairs:
            return False
        if self.logical_attempts_used >= self.max_logical_attempts:
            return False
        if not self.can_make_provider_call():
            return False
        return True

    def can_provider_retry(self) -> bool:
        if self.is_deadline_exceeded:
            return False
        if self.consecutive_provider_retries >= self.max_provider_retries_per_transient:
            return False
        if not self.can_make_provider_call():
            return False
        return True

    def record_provider_call(self) -> None:
        self.provider_calls_used += 1

    def record_logical_attempt(self) -> None:
        self.logical_attempts_used += 1
        self.consecutive_provider_retries = 0

    def record_validation_repair(self) -> None:
        self.validation_repairs_used += 1

    def record_provider_retry(self) -> None:
        self.consecutive_provider_retries += 1


class NoProgressDetector:
    """Detects when consecutive validation repair attempts produce the identical failure signature."""

    def __init__(self) -> None:
        self._history: list[str] = []

    @staticmethod
    def compute_signature(
        parsed_data: dict[str, Any] | None, raw_output: str, issues: list[ValidationIssue]
    ) -> str:
        """Compute deterministic SHA-256 hash of output payload + sorted issue codes."""
        if parsed_data is not None:
            data_str = json.dumps(parsed_data, sort_keys=True, separators=(",", ":"))
        else:
            data_str = raw_output.strip()

        sorted_issues = sorted({issue.code for issue in issues})
        signature_content = f"{data_str}::" + ",".join(sorted_issues)
        return hashlib.sha256(signature_content.encode("utf-8")).hexdigest()

    def check_and_record(
        self, parsed_data: dict[str, Any] | None, raw_output: str, issues: list[ValidationIssue]
    ) -> bool:
        """Returns True if progress is being made, False if the model is repeating the exact same failure."""
        sig = self.compute_signature(parsed_data, raw_output, issues)
        if self._history and self._history[-1] == sig:
            return False
        self._history.append(sig)
        return True


class RetryPolicy:
    """Evaluates attempt failures against budgets and determines disposition."""

    @staticmethod
    def decide(
        failure_code: FailureCode,
        budget: RetryBudget,
        issues: list[ValidationIssue] | None = None,
        progress_made: bool = True,
    ) -> RetryDisposition:
        if budget.is_deadline_exceeded:
            return RetryDisposition.STOP

        base_disposition = FAILURE_DISPOSITIONS.get(failure_code, RetryDisposition.STOP)

        if base_disposition == RetryDisposition.PROVIDER_RETRY:
            if budget.can_provider_retry():
                return RetryDisposition.PROVIDER_RETRY
            return RetryDisposition.STOP

        if base_disposition == RetryDisposition.VALIDATION_REPAIR:
            if not progress_made:
                return RetryDisposition.STOP
            if issues:
                has_repairable = any(issue.repairable for issue in issues)
                if not has_repairable:
                    return RetryDisposition.STOP
            if budget.can_validation_repair():
                return RetryDisposition.VALIDATION_REPAIR
            return RetryDisposition.STOP

        return RetryDisposition.STOP
