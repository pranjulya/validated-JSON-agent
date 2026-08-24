from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.infrastructure.providers.resilience import ResilientLLMProvider
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
    ProviderSuccess,
    Usage,
)
from structured_output_gateway.ports.time import Clock, RandomSource, Sleeper

T0 = datetime(2026, 8, 24, 10, 0, tzinfo=UTC)


class _CountingProvider(LLMProvider):
    def __init__(self, *outcomes: ProviderSuccess | ProviderError) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[ProviderRequest] = []

    def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError:
        self.calls.append(request)
        return self.outcomes.pop(0)


class _FakeClock(Clock):
    def __init__(self, now: datetime = T0) -> None:
        self.now_value = now

    def now(self) -> datetime:
        return self.now_value

    def advance(self, seconds: float) -> None:
        self.now_value += timedelta(seconds=seconds)


class _FakeSleeper(Sleeper):
    def __init__(self, clock: _FakeClock) -> None:
        self._clock = clock
        self.delays: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self._clock.advance(seconds)


class _ScriptedRandom(RandomSource):
    def __init__(self, choices: list[str]) -> None:
        self._choices = choices
        self.bounds: list[tuple[float, float]] = []

    def uniform(self, minimum: float, maximum: float) -> float:
        self.bounds.append((minimum, maximum))
        choice = self._choices.pop(0)
        return minimum if choice == "minimum" else maximum


def _request() -> ProviderRequest:
    return ProviderRequest(
        messages=({"role": "user", "content": "input"},),
        json_schema={"type": "object"},
        model_alias="default",
        max_output_tokens=100,
        deadline=T0,
    )


def _budget() -> RetryBudget:
    return RetryBudget(deadline=T0 + timedelta(seconds=60))


def _success() -> ProviderSuccess:
    return ProviderSuccess(
        payload={"ok": True},
        text=None,
        usage=Usage(input_tokens=10, output_tokens=5),
        provider_request_id="provider-request-1",
        finish_reason="stop",
        refused=False,
    )


def test_resilient_provider_returns_a_successful_first_inner_call() -> None:
    success = _success()
    provider = _CountingProvider(success)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is success
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is None
    assert len(provider.calls) == 1
    assert sleeper.delays == []


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        (ProviderErrorKind.auth, FailureCode.PROVIDER_AUTH_ERROR),
        (ProviderErrorKind.bad_request, FailureCode.PROVIDER_BAD_REQUEST),
        (ProviderErrorKind.refusal, FailureCode.PROVIDER_REFUSAL),
        (ProviderErrorKind.content_policy, FailureCode.CONTENT_POLICY_ERROR),
        (ProviderErrorKind.unknown, FailureCode.INTERNAL_ERROR),
    ],
)
def test_resilient_provider_stops_after_one_non_retryable_failure(
    kind: ProviderErrorKind, code: FailureCode
) -> None:
    failure = ProviderError(kind, detail="timeout")
    provider = _CountingProvider(failure)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is code
    assert len(provider.calls) == 1
    assert sleeper.delays == []


@pytest.mark.parametrize(
    ("outcomes", "choices", "expected_delays", "expected_bounds"),
    [
        (
            [ProviderError(ProviderErrorKind.timeout), _success()],
            ["minimum"],
            [0.0],
            [(0.0, 0.25)],
        ),
        (
            [ProviderError(ProviderErrorKind.rate_limit), _success()],
            ["maximum"],
            [0.25],
            [(0.0, 0.25)],
        ),
        (
            [
                ProviderError(ProviderErrorKind.unavailable),
                ProviderError(ProviderErrorKind.unavailable),
                _success(),
            ],
            ["minimum", "maximum"],
            [0.0, 0.5],
            [(0.0, 0.25), (0.0, 0.5)],
        ),
    ],
)
def test_resilient_provider_retries_transient_outcomes_with_full_jitter_then_succeeds(
    outcomes: list[ProviderSuccess | ProviderError],
    choices: list[str],
    expected_delays: list[float],
    expected_bounds: list[tuple[float, float]],
) -> None:
    provider = _CountingProvider(*outcomes)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(choices)
    request = _request()

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        request, _budget()
    )

    assert outcome.result is outcomes[-1]
    assert outcome.provider_calls == len(outcomes)
    assert outcome.provider_retries == len(outcomes) - 1
    assert outcome.terminal_failure is None
    assert all(call is request for call in provider.calls)
    assert sleeper.delays == expected_delays
    assert random.bounds == expected_bounds


@pytest.mark.parametrize(
    ("kind", "cause_code"),
    [
        (ProviderErrorKind.timeout, FailureCode.PROVIDER_TIMEOUT),
        (ProviderErrorKind.rate_limit, FailureCode.PROVIDER_RATE_LIMIT),
    ],
)
def test_resilient_provider_returns_exhausted_failure_after_transient_retry_streak(
    kind: ProviderErrorKind, cause_code: FailureCode
) -> None:
    failures = [ProviderError(kind) for _ in range(3)]
    provider = _CountingProvider(*failures)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(["minimum", "minimum"])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is failures[-1]
    assert outcome.provider_calls == 3
    assert outcome.provider_retries == 2
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.PROVIDER_RETRY_EXHAUSTED
    assert outcome.terminal_failure.cause_code is cause_code
    assert len(provider.calls) == 3
    assert sleeper.delays == [0.0, 0.0]


def test_resilient_provider_caps_transient_streak_at_two_retries_despite_larger_budget() -> None:
    failures = [ProviderError(ProviderErrorKind.timeout) for _ in range(5)]
    provider = _CountingProvider(*failures)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(["minimum", "minimum", "minimum", "minimum"])
    budget = RetryBudget(
        deadline=T0 + timedelta(seconds=60),
        provider_retries_remaining=4,
        provider_calls_remaining=5,
    )

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), budget
    )

    assert outcome.result is failures[2]
    assert outcome.provider_calls == 3
    assert outcome.provider_retries == 2
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.PROVIDER_RETRY_EXHAUSTED
    assert outcome.terminal_failure.cause_code is FailureCode.PROVIDER_TIMEOUT
    assert len(provider.calls) == 3
    assert sleeper.delays == [0.0, 0.0]


def test_resilient_provider_returns_exhausted_failure_when_call_budget_ends_after_timeout() -> None:
    failure = ProviderError(ProviderErrorKind.timeout)
    provider = _CountingProvider(failure)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])
    budget = RetryBudget(deadline=T0 + timedelta(seconds=60), provider_calls_remaining=1)

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), budget
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.PROVIDER_RETRY_EXHAUSTED
    assert outcome.terminal_failure.cause_code is FailureCode.PROVIDER_TIMEOUT
    assert len(provider.calls) == 1
    assert sleeper.delays == []


def test_resilient_provider_preserves_first_transient_failure_with_zero_retry_budget() -> None:
    failure = ProviderError(ProviderErrorKind.timeout)
    provider = _CountingProvider(failure)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])
    budget = RetryBudget(deadline=T0 + timedelta(seconds=60), provider_retries_remaining=0)

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), budget
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.PROVIDER_TIMEOUT
    assert outcome.terminal_failure.cause_code is None
    assert len(provider.calls) == 1
    assert sleeper.delays == []
