from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure, FailureCode
from structured_output_gateway.domain.policies import RetryBudget, RetryPolicy
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderOutcome,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
)
from structured_output_gateway.ports.time import Clock, RandomSource, Sleeper

BASE_DELAY_SECONDS = 0.25
CAP_DELAY_SECONDS = 8.0


class RequestCancelled(Exception):
    pass


@dataclass(frozen=True, slots=True)
class _PolicySleeper:
    sleeper: Sleeper

    def sleep(self, seconds: float) -> None:
        self.sleeper.sleep(seconds)


def _full_jitter(retry_index: int, rng: RandomSource) -> float:
    high = min(CAP_DELAY_SECONDS, BASE_DELAY_SECONDS * (2**retry_index))
    return rng.uniform(0.0, high)


def _exhausted_failure(cause_code: FailureCode) -> Failure:
    return Failure.from_code(FailureCode.PROVIDER_RETRY_EXHAUSTED, cause_code=cause_code)


class ResilientLLMProvider:
    def __init__(
        self,
        inner: LLMProvider,
        clock: Clock,
        sleeper: Sleeper,
        rng: RandomSource,
    ) -> None:
        self._inner = inner
        self._clock = clock
        self._sleeper = sleeper
        self._rng = rng

    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: Callable[[], bool] | None = None,
    ) -> ResilientOutcome:
        def is_cancelled() -> bool:
            return bool(cancelled and cancelled())

        calls = 0
        retries = 0
        last_failure: Failure | None = None

        while True:
            if is_cancelled():
                raise RequestCancelled("request cancelled")

            now = self._clock.now()
            if now >= request.deadline or now >= budget.deadline:
                failure = Failure.from_code(FailureCode.DEADLINE_EXCEEDED)
                return ResilientOutcome(
                    result=failure,  # type: ignore[arg-type]
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=failure,
                )

            if budget.provider_calls_remaining == 0:
                cause = last_failure.code if last_failure else FailureCode.PROVIDER_TIMEOUT
                failure = _exhausted_failure(cause)
                return ResilientOutcome(
                    result=failure,  # type: ignore[arg-type]
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=failure,
                )

            outcome: ProviderOutcome = self._inner.generate(request)
            calls += 1
            try:
                budget = budget.with_provider_call(is_retry=retries > 0)
            except ValueError:
                pass

            if isinstance(outcome, ProviderSuccess):
                return ResilientOutcome(
                    result=outcome,
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=None,
                )

            failure = FailureClassifier.classify(outcome)
            last_failure = failure

            action = RetryPolicy.decide(failure, budget, self._clock.now())
            from structured_output_gateway.domain.policies import RetryAction

            if action is not RetryAction.provider_retry:
                exhausted = _exhausted_failure(failure.code)
                return ResilientOutcome(
                    result=outcome,
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=exhausted if retries >= 2 else failure,
                )

            delay: float
            retry_after = getattr(outcome, "retry_after_seconds", None)
            if (
                isinstance(retry_after, (int, float))
                and not math.isinf(float(retry_after))
                and not math.isnan(float(retry_after))
                and float(retry_after) >= 0
            ):
                candidate = float(retry_after)
                if self._clock.now() + _to_timedelta(candidate) < min(
                    request.deadline, budget.deadline
                ):
                    delay = candidate
                else:
                    failure = Failure.from_code(FailureCode.DEADLINE_EXCEEDED)
                    return ResilientOutcome(
                        result=failure,  # type: ignore[arg-type]
                        provider_calls=calls,
                        provider_retries=retries,
                        terminal_failure=failure,
                    )
            else:
                delay = _full_jitter(retries, self._rng)

            deadline = min(request.deadline, budget.deadline)
            if self._clock.now() + _to_timedelta(delay) >= deadline:
                failure = Failure.from_code(FailureCode.DEADLINE_EXCEEDED)
                return ResilientOutcome(
                    result=failure,  # type: ignore[arg-type]
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=failure,
                )

            if is_cancelled():
                raise RequestCancelled("request cancelled")

            self._sleeper.sleep(delay)
            retries += 1
            if retries > 2:
                assert last_failure is not None
                failure = _exhausted_failure(last_failure.code)
                return ResilientOutcome(
                    result=failure,  # type: ignore[arg-type]
                    provider_calls=calls,
                    provider_retries=retries,
                    terminal_failure=failure,
                )


def _to_timedelta(seconds: float) -> Any:
    from datetime import timedelta

    return timedelta(seconds=seconds)
