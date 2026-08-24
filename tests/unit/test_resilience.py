from __future__ import annotations

from datetime import UTC, datetime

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

T0 = datetime(2026, 8, 24, 10, 0, tzinfo=UTC)


class _CountingProvider(LLMProvider):
    def __init__(self, outcome: ProviderSuccess | ProviderError) -> None:
        self.outcome = outcome
        self.calls: list[ProviderRequest] = []

    def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError:
        self.calls.append(request)
        return self.outcome


def _request() -> ProviderRequest:
    return ProviderRequest(
        messages=({"role": "user", "content": "input"},),
        json_schema={"type": "object"},
        model_alias="default",
        max_output_tokens=100,
        deadline=T0,
    )


def _budget() -> RetryBudget:
    return RetryBudget(deadline=T0)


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
    provider = _CountingProvider(_success())

    outcome = ResilientLLMProvider(provider).generate(_request(), _budget())

    assert outcome.result is provider.outcome
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is None
    assert len(provider.calls) == 1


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
    provider = _CountingProvider(ProviderError(kind, detail="timeout"))

    outcome = ResilientLLMProvider(provider).generate(_request(), _budget())

    assert outcome.result is provider.outcome
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.terminal_failure is not None
    assert outcome.terminal_failure.code is code
    assert len(provider.calls) == 1
