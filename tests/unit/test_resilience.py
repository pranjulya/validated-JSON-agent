from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.infrastructure.providers.resilience import (
    RequestCancelled,
    ResilientLLMProvider,
)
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


class _OversleepingFakeSleeper(_FakeSleeper):
    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self._clock.advance(seconds + 1.0)


class _FakeCancellation:
    def __init__(self, cancelled: bool = False) -> None:
        self.cancelled = cancelled

    def __call__(self) -> bool:
        return self.cancelled


class _CancellingFakeSleeper(_FakeSleeper):
    def __init__(self, clock: _FakeClock, cancellation: _FakeCancellation) -> None:
        super().__init__(clock)
        self._cancellation = cancellation

    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self._cancellation.cancelled = True


class _ScriptedRandom(RandomSource):
    def __init__(self, choices: list[str]) -> None:
        self._choices = choices
        self.bounds: list[tuple[float, float]] = []

    def uniform(self, minimum: float, maximum: float) -> float:
        self.bounds.append((minimum, maximum))
        choice = self._choices.pop(0)
        return minimum if choice == "minimum" else maximum


class _CancellingRandom(RandomSource):
    def __init__(self, cancellation: _FakeCancellation) -> None:
        self._cancellation = cancellation
        self.bounds: list[tuple[float, float]] = []

    def uniform(self, minimum: float, maximum: float) -> float:
        self.bounds.append((minimum, maximum))
        self._cancellation.cancelled = True
        return maximum


class _AdvancingRandom(RandomSource):
    def __init__(self, clock: _FakeClock, seconds: float) -> None:
        self._clock = clock
        self._seconds = seconds
        self.bounds: list[tuple[float, float]] = []

    def uniform(self, minimum: float, maximum: float) -> float:
        self.bounds.append((minimum, maximum))
        self._clock.advance(self._seconds)
        return minimum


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


def test_resilient_provider_normalizes_unexpected_inner_exception() -> None:
    class _ExplodingProvider(LLMProvider):
        def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError:
            raise RuntimeError("provider defect")

    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)

    outcome = ResilientLLMProvider(
        _ExplodingProvider(),
        clock=clock,
        sleeper=sleeper,
        random=_ScriptedRandom([]),
    ).generate(_request(), _budget())

    assert isinstance(outcome.result, ProviderError)
    assert outcome.result.kind is ProviderErrorKind.unknown
    assert outcome.result.detail == "unexpected_provider_exception"
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.INTERNAL_ERROR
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


@pytest.mark.parametrize("now", [T0, T0 + timedelta(seconds=1)])
def test_resilient_provider_does_not_call_at_or_after_deadline(now: datetime) -> None:
    provider = _CountingProvider(_success())
    clock = _FakeClock(now)
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])
    budget = RetryBudget(deadline=T0)

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), budget
    )

    assert isinstance(outcome.result, ProviderError)
    assert outcome.result.kind is ProviderErrorKind.timeout
    assert outcome.provider_calls == 0
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert outcome.terminal_failure.cause_code is None
    assert provider.calls == []
    assert sleeper.delays == []
    assert random.bounds == []


@pytest.mark.parametrize("remaining_seconds", [0.25, 0.01])
def test_resilient_provider_skips_jitter_that_lands_on_or_after_deadline(
    remaining_seconds: float,
) -> None:
    failure = ProviderError(ProviderErrorKind.timeout)
    provider = _CountingProvider(failure, _success())
    deadline = T0 + timedelta(seconds=60)
    clock = _FakeClock(deadline - timedelta(seconds=remaining_seconds))
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(["maximum"])
    budget = RetryBudget(deadline=deadline)

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), budget
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert outcome.terminal_failure.cause_code is None
    assert len(provider.calls) == 1
    assert sleeper.delays == []
    assert random.bounds == [(0.0, 0.25)]


def test_resilient_provider_rechecks_deadline_after_delay_selection_before_sleep() -> None:
    failure = ProviderError(ProviderErrorKind.timeout)
    provider = _CountingProvider(failure, _success())
    deadline = T0 + timedelta(seconds=1)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _AdvancingRandom(clock, seconds=1.0)

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), RetryBudget(deadline=deadline)
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert len(provider.calls) == 1
    assert sleeper.delays == []
    assert random.bounds == [(0.0, 0.25)]


def test_resilient_provider_rechecks_deadline_before_call_after_sleep() -> None:
    failure = ProviderError(ProviderErrorKind.rate_limit, retry_after_seconds=59.0)
    provider = _CountingProvider(failure, _success())
    clock = _FakeClock()
    sleeper = _OversleepingFakeSleeper(clock)
    random = _ScriptedRandom([])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is failure
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert outcome.terminal_failure.cause_code is None
    assert len(provider.calls) == 1
    assert sleeper.delays == [59.0]
    assert random.bounds == []


@pytest.mark.parametrize("retry_after_seconds", [0.0, 1.0, 2.0])
def test_resilient_provider_honors_retry_after_that_strictly_fits_deadline(
    retry_after_seconds: float,
) -> None:
    failure = ProviderError(
        ProviderErrorKind.rate_limit,
        retry_after_seconds=retry_after_seconds,
    )
    success = _success()
    provider = _CountingProvider(failure, success)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is success
    assert outcome.provider_calls == 2
    assert outcome.provider_retries == 1
    assert outcome.terminal_failure is None
    assert sleeper.delays == [retry_after_seconds]
    assert clock.now() == T0 + timedelta(seconds=retry_after_seconds)
    assert random.bounds == []


@pytest.mark.parametrize("retry_after_seconds", [-1.0, float("nan"), float("inf")])
def test_resilient_provider_uses_jitter_for_invalid_retry_after(
    retry_after_seconds: float,
) -> None:
    failure = ProviderError(
        ProviderErrorKind.rate_limit,
        retry_after_seconds=retry_after_seconds,
    )
    success = _success()
    provider = _CountingProvider(failure, success)
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(["maximum"])

    outcome = ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
        _request(), _budget()
    )

    assert outcome.result is success
    assert outcome.provider_calls == 2
    assert outcome.provider_retries == 1
    assert outcome.terminal_failure is None
    assert sleeper.delays == [0.25]
    assert random.bounds == [(0.0, 0.25)]


@pytest.mark.parametrize("retry_after_seconds", [60.0, 100.0, 120.0, 1e308])
def test_resilient_provider_stops_when_retry_after_lands_on_or_after_deadline(
    retry_after_seconds: float,
) -> None:
    failure = ProviderError(
        ProviderErrorKind.rate_limit,
        retry_after_seconds=retry_after_seconds,
    )
    provider = _CountingProvider(failure, _success())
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
    assert outcome.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert outcome.terminal_failure.cause_code is None
    assert len(provider.calls) == 1
    assert sleeper.delays == []
    assert random.bounds == []


@pytest.mark.parametrize("deadline", [T0 + timedelta(seconds=60), T0])
def test_resilient_provider_cancelled_before_first_call_does_no_work(
    deadline: datetime,
) -> None:
    provider = _CountingProvider(_success())
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom([])
    cancellation = _FakeCancellation(cancelled=True)
    budget = RetryBudget(deadline=deadline)

    with pytest.raises(RequestCancelled):
        ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
            _request(), budget, cancellation
        )

    assert provider.calls == []
    assert sleeper.delays == []
    assert random.bounds == []


def test_resilient_provider_cancelled_after_transient_call_does_not_sleep() -> None:
    cancellation = _FakeCancellation()

    class _CancellingProvider(_CountingProvider):
        def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError:
            result = super().generate(request)
            cancellation.cancelled = True
            return result

    provider = _CancellingProvider(ProviderError(ProviderErrorKind.timeout), _success())
    clock = _FakeClock(T0 + timedelta(seconds=59.75))
    sleeper = _FakeSleeper(clock)
    random = _ScriptedRandom(["maximum"])

    with pytest.raises(RequestCancelled):
        ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
            _request(), _budget(), cancellation
        )

    assert len(provider.calls) == 1
    assert sleeper.delays == []


def test_resilient_provider_cancelled_during_jitter_does_not_sleep() -> None:
    cancellation = _FakeCancellation()
    provider = _CountingProvider(ProviderError(ProviderErrorKind.timeout), _success())
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    random = _CancellingRandom(cancellation)

    with pytest.raises(RequestCancelled):
        ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
            _request(), _budget(), cancellation
        )

    assert len(provider.calls) == 1
    assert sleeper.delays == []
    assert random.bounds == [(0.0, 0.25)]


def test_resilient_provider_cancelled_during_sleep_does_not_call_again() -> None:
    cancellation = _FakeCancellation()
    provider = _CountingProvider(ProviderError(ProviderErrorKind.timeout), _success())
    clock = _FakeClock()
    sleeper = _CancellingFakeSleeper(clock, cancellation)
    random = _ScriptedRandom(["maximum"])

    with pytest.raises(RequestCancelled):
        ResilientLLMProvider(provider, clock=clock, sleeper=sleeper, random=random).generate(
            _request(), _budget(), cancellation
        )

    assert len(provider.calls) == 1
    assert sleeper.delays == [0.25]
    assert random.bounds == [(0.0, 0.25)]
