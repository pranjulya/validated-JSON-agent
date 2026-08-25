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

T0 = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)


class _FakeClock:
    def __init__(self, now: datetime = T0) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)


class _FakeSleeper:
    def __init__(self, clock: _FakeClock) -> None:
        self.clock = clock
        self.delays: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self.clock.advance(seconds)

    def called_delays(self) -> tuple[float, ...]:
        return tuple(self.delays)


class _FakeRng:
    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def uniform(self, a: float, b: float) -> float:
        del a, b
        return self.value


class _QueueProvider(LLMProvider):
    def __init__(self, outcomes: list[ProviderSuccess | ProviderError]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate(self, request: ProviderRequest):
        self.calls += 1
        assert self.outcomes
        return self.outcomes.pop(0)


def _request(deadline: datetime | None = None) -> ProviderRequest:
    return ProviderRequest(
        messages=({"role": "user", "content": "hi"},),
        json_schema={"type": "object"},
        model_alias="default",
        max_output_tokens=10,
        deadline=deadline or (T0 + timedelta(seconds=60)),
        schema_name="customer_profile_v1",
    )


def _success() -> ProviderSuccess:
    return ProviderSuccess(
        payload={"ok": True},
        text='{"ok": true}',
        usage=Usage(),
        provider_request_id=None,
        finish_reason="stop",
        refused=False,
    )


def _budget(**overrides) -> RetryBudget:
    base = {"deadline": T0 + timedelta(seconds=60)}
    base.update(overrides)
    return RetryBudget(**base)  # type: ignore[arg-type]


def test_non_retryable_calls_once() -> None:
    for kind in (
        ProviderErrorKind.auth,
        ProviderErrorKind.bad_request,
        ProviderErrorKind.refusal,
        ProviderErrorKind.content_policy,
        ProviderErrorKind.unknown,
    ):
        clock = _FakeClock()
        sleeper = _FakeSleeper(clock)
        provider = _QueueProvider([ProviderError(kind)])
        resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng())
        res = resilient.generate(_request(), _budget())
        assert provider.calls == 1
        assert len(sleeper.delays) == 0
        assert res.provider_calls == 1


def test_retryable_then_success() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider([ProviderError(ProviderErrorKind.timeout), _success()])
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng(value=0.0))
    res = resilient.generate(_request(), _budget())
    assert provider.calls == 2
    assert len(sleeper.delays) == 1
    assert res.provider_calls == 2
    assert isinstance(res.result, ProviderSuccess)


def test_exhaustion_carries_cause() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider([ProviderError(ProviderErrorKind.timeout)] * 5)
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng())
    res = resilient.generate(_request(), _budget())
    assert res.terminal_failure is not None
    assert res.terminal_failure.code is FailureCode.PROVIDER_RETRY_EXHAUSTED
    assert res.terminal_failure.cause_code is FailureCode.PROVIDER_TIMEOUT


def test_deadline_beats_retry() -> None:
    clock = _FakeClock(now=T0 + timedelta(seconds=60))
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider([ProviderError(ProviderErrorKind.timeout)])
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng())
    res = resilient.generate(_request(deadline=T0 + timedelta(seconds=60)), _budget())
    assert res.terminal_failure is not None
    assert res.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert provider.calls == 0


def test_retry_after_honored_when_fits() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider(
        [ProviderError(ProviderErrorKind.rate_limit, retry_after_seconds=2.0), _success()]
    )
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng(value=999))
    res = resilient.generate(_request(), _budget())
    assert sleeper.delays[0] == 2.0
    assert isinstance(res.result, ProviderSuccess)


def test_retry_after_ignored_when_does_not_fit_deadline() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider(
        [ProviderError(ProviderErrorKind.rate_limit, retry_after_seconds=100)]
    )
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng())
    res = resilient.generate(
        _request(deadline=T0 + timedelta(seconds=10)), _budget(deadline=T0 + timedelta(seconds=10))
    )
    assert res.terminal_failure is not None
    assert res.terminal_failure.code is FailureCode.DEADLINE_EXCEEDED
    assert provider.calls == 1


def test_cancel_before_first_call() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider([ProviderError(ProviderErrorKind.timeout)])
    resilient = ResilientLLMProvider(provider, clock, sleeper, _FakeRng())
    with pytest.raises(RequestCancelled):
        resilient.generate(_request(), _budget(), cancelled=lambda: True)


def test_jitter_bounds() -> None:
    clock = _FakeClock()
    sleeper = _FakeSleeper(clock)
    provider = _QueueProvider([ProviderError(ProviderErrorKind.timeout), _success()])
    # First retry high = 0.25
    rng = _FakeRng(value=0.25)
    resilient = ResilientLLMProvider(provider, clock, sleeper, rng)
    resilient.generate(_request(), _budget())
    assert sleeper.delays[0] == 0.25

    clock2 = _FakeClock()
    sleeper2 = _FakeSleeper(clock2)
    provider2 = _QueueProvider([ProviderError(ProviderErrorKind.timeout), _success()])
    rng2 = _FakeRng(value=0.0)
    resilient2 = ResilientLLMProvider(provider2, clock2, sleeper2, rng2)
    resilient2.generate(_request(), _budget())
    assert sleeper2.delays[0] == 0.0
