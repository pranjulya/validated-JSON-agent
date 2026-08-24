from __future__ import annotations

import math

from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure, FailureCode, RetryDomain
from structured_output_gateway.domain.policies import RetryAction, RetryBudget, RetryPolicy
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
)
from structured_output_gateway.ports.time import CancellationToken, Clock, RandomSource, Sleeper

__all__ = ["ResilientLLMProvider"]

BASE_DELAY_SECONDS = 0.25
CAP_DELAY_SECONDS = 8.0
MAX_PROVIDER_RETRIES_PER_STREAK = 2


class RequestCancelled(Exception):
    """Stop internal request work without creating a public failure."""


class ResilientLLMProvider:
    """Execute normalized provider calls with bounded provider retries."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        clock: Clock,
        sleeper: Sleeper,
        random: RandomSource,
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._sleeper = sleeper
        self._random = random

    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        current_budget = budget
        provider_calls = 0
        provider_retries = 0
        last_error: ProviderError | None = None
        while True:
            if cancelled is not None and cancelled():
                raise RequestCancelled("request cancelled")
            if self._clock.now() >= current_budget.deadline:
                return ResilientOutcome(
                    result=last_error
                    or ProviderError(
                        ProviderErrorKind.timeout,
                        detail="deadline_exceeded",
                    ),
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                    terminal_failure=Failure.from_code(FailureCode.DEADLINE_EXCEEDED),
                )
            is_retry = provider_calls > 0
            current_budget = current_budget.with_provider_call(is_retry=is_retry)
            try:
                result = self._provider.generate(request)
            except Exception:
                provider_calls += 1
                return ResilientOutcome(
                    result=ProviderError(
                        ProviderErrorKind.unknown,
                        detail="unexpected_provider_exception",
                    ),
                    provider_calls=provider_calls,
                    provider_retries=provider_retries + int(is_retry),
                    terminal_failure=Failure.from_code(FailureCode.INTERNAL_ERROR),
                )
            provider_calls += 1
            if is_retry:
                provider_retries += 1
            if isinstance(result, ProviderSuccess):
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                )

            last_error = result
            failure = FailureClassifier.classify(result)
            decision_time = self._clock.now()
            action = RetryPolicy.decide(failure, current_budget, decision_time)
            if decision_time >= current_budget.deadline:
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                    terminal_failure=Failure.from_code(FailureCode.DEADLINE_EXCEEDED),
                )
            if (
                action is not RetryAction.provider_retry
                or provider_retries >= MAX_PROVIDER_RETRIES_PER_STREAK
            ):
                terminal_failure = failure
                if failure.retry_domain is RetryDomain.provider_retry and (
                    current_budget.provider_calls_remaining == 0
                    or provider_retries >= MAX_PROVIDER_RETRIES_PER_STREAK
                    or (provider_retries > 0 and current_budget.provider_retries_remaining == 0)
                ):
                    terminal_failure = Failure.from_code(
                        FailureCode.PROVIDER_RETRY_EXHAUSTED,
                        cause_code=failure.code,
                    )
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                    terminal_failure=terminal_failure,
                )

            if cancelled is not None and cancelled():
                raise RequestCancelled("request cancelled")
            selection_time = self._clock.now()
            if selection_time >= current_budget.deadline:
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                    terminal_failure=Failure.from_code(FailureCode.DEADLINE_EXCEEDED),
                )
            maximum_delay = min(CAP_DELAY_SECONDS, BASE_DELAY_SECONDS * (2**provider_retries))
            retry_after = result.retry_after_seconds
            delay = (
                retry_after
                if retry_after is not None and math.isfinite(retry_after) and retry_after >= 0
                else self._random.uniform(0.0, maximum_delay)
            )
            if cancelled is not None and cancelled():
                raise RequestCancelled("request cancelled")
            sleep_time = self._clock.now()
            remaining_seconds = (current_budget.deadline - sleep_time).total_seconds()
            if remaining_seconds <= 0 or delay >= remaining_seconds:
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                    terminal_failure=Failure.from_code(FailureCode.DEADLINE_EXCEEDED),
                )
            self._sleeper.sleep(delay)
