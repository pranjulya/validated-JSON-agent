from __future__ import annotations

import math
import time
from datetime import UTC, datetime, timedelta

import pytest

from structured_output_gateway.ports.provider import ProviderError, ProviderErrorKind
from tests.eval.helpers import (
    RepeatProvider,
    auth,
    eval_client,
    load_golden_cases,
    success_from_case,
)

PASS_CASE = next(
    c
    for _, c in load_golden_cases()
    if c["schema_name"] == "customer_profile" and c["expect_layer"] == "pass"
)


class _FrozenClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)


class _InstantSleeper:
    def __init__(self, clock: _FrozenClock) -> None:
        self.clock = clock
        self.delays: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self.clock.advance(seconds)

    def called_delays(self) -> tuple[float, ...]:
        return tuple(self.delays)


class _ZeroRng:
    def uniform(self, a: float, b: float) -> float:
        del b
        return a


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[index]


@pytest.mark.slow
def test_first_attempt_success_load_p95() -> None:
    provider = RepeatProvider(success_from_case(PASS_CASE))
    client = eval_client(provider, rate_limit_per_minute=10_000, max_concurrency=32)
    body = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": PASS_CASE["input"],
    }
    latencies: list[float] = []
    for _ in range(200):
        started = time.perf_counter()
        resp = client.post("/v1/generations", headers=auth(), json=body)
        latencies.append(time.perf_counter() - started)
        assert resp.status_code == 200, resp.text
    p95 = _p95(latencies)
    # Fake provider sleeps 0s; this is gateway overhead only.
    assert p95 < 1.0
    assert provider.calls == 200


@pytest.mark.slow
def test_worst_case_timeout_amplification_stays_inside_budget() -> None:
    clock = _FrozenClock()
    sleeper = _InstantSleeper(clock)
    provider = RepeatProvider(ProviderError(ProviderErrorKind.timeout, detail="sdk_timeout"))
    client = eval_client(
        provider,
        rate_limit_per_minute=10_000,
        max_concurrency=32,
        sleeper=sleeper,
        random_source=_ZeroRng(),
        clock=clock,
    )
    body = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": PASS_CASE["input"],
    }
    calls_before = 0
    for _ in range(20):
        before = provider.calls
        resp = client.post("/v1/generations", headers=auth(), json=body)
        used = provider.calls - before
        assert used <= 5
        assert resp.status_code in {503, 504}
        assert "data" not in resp.json()
        calls_before += used
    assert provider.calls == calls_before
    assert provider.calls <= 20 * 5
