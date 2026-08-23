from __future__ import annotations

import enum
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from structured_output_gateway.domain.failures import Failure, RetryDomain


class RetryAction(enum.StrEnum):
    stop = "stop"
    provider_retry = "provider_retry"
    validation_repair = "validation_repair"


@dataclass(frozen=True, slots=True)
class RetryBudget:
    deadline: datetime
    validation_repairs_remaining: int = 2
    provider_retries_remaining: int = 2
    provider_calls_remaining: int = 5
    logical_attempts_remaining: int = 3
    persist_retries_remaining: int = 3

    def __post_init__(self) -> None:
        if self.deadline.tzinfo is None or self.deadline.utcoffset() is None:
            raise ValueError("deadline must be timezone-aware UTC")
        if self.deadline.utcoffset() != timedelta(0):
            raise ValueError("deadline must be timezone-aware UTC")
        counters = (
            self.validation_repairs_remaining,
            self.provider_retries_remaining,
            self.provider_calls_remaining,
            self.logical_attempts_remaining,
            self.persist_retries_remaining,
        )
        if any(value < 0 for value in counters):
            raise ValueError("retry budget counters must be non-negative")

    def with_provider_call(self, *, is_retry: bool = False) -> RetryBudget:
        if self.provider_calls_remaining == 0:
            raise ValueError("provider call budget exhausted")
        if is_retry and self.provider_retries_remaining == 0:
            raise ValueError("provider retry budget exhausted")
        return replace(
            self,
            provider_calls_remaining=self.provider_calls_remaining - 1,
            provider_retries_remaining=(
                self.provider_retries_remaining - 1 if is_retry else self.provider_retries_remaining
            ),
        )

    def with_validation_repair(self) -> RetryBudget:
        if self.validation_repairs_remaining == 0 or self.logical_attempts_remaining <= 1:
            raise ValueError("validation repair budget exhausted")
        return replace(
            self,
            validation_repairs_remaining=self.validation_repairs_remaining - 1,
            logical_attempts_remaining=self.logical_attempts_remaining - 1,
        )


class RetryPolicy:
    @staticmethod
    def decide(failure: Failure, budget: RetryBudget, now: datetime) -> RetryAction:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        if now >= budget.deadline:
            return RetryAction.stop
        if failure.retry_domain in {RetryDomain.never, RetryDomain.stop}:
            return RetryAction.stop
        if failure.retry_domain is RetryDomain.provider_retry:
            if budget.provider_calls_remaining == 0 or budget.provider_retries_remaining == 0:
                return RetryAction.stop
            return RetryAction.provider_retry
        if failure.retry_domain is RetryDomain.validation_repair:
            if budget.validation_repairs_remaining == 0 or budget.logical_attempts_remaining <= 1:
                return RetryAction.stop
            return RetryAction.validation_repair
        return RetryAction.stop
