from __future__ import annotations

from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure, FailureCode, RetryDomain
from structured_output_gateway.domain.policies import RetryAction, RetryBudget, RetryPolicy
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
)
from structured_output_gateway.ports.time import CancellationToken, Clock, RandomSource, Sleeper

__all__ = ["ResilientLLMProvider"]

BASE_DELAY_SECONDS = 0.25
CAP_DELAY_SECONDS = 8.0
MAX_PROVIDER_RETRIES_PER_STREAK = 2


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
        while True:
            current_budget = current_budget.with_provider_call(is_retry=provider_calls > 0)
            result = self._provider.generate(request)
            provider_calls += 1
            if isinstance(result, ProviderSuccess):
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=provider_retries,
                )

            failure = FailureClassifier.classify(result)
            action = RetryPolicy.decide(failure, current_budget, self._clock.now())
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

            maximum_delay = min(CAP_DELAY_SECONDS, BASE_DELAY_SECONDS * (2**provider_retries))
            self._sleeper.sleep(self._random.uniform(0.0, maximum_delay))
            provider_retries += 1
