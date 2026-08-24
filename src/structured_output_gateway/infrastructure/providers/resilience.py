from __future__ import annotations

from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
)
from structured_output_gateway.ports.time import CancellationToken

__all__ = ["ResilientLLMProvider"]


class ResilientLLMProvider:
    """Execute one normalized provider call; retry behavior is added incrementally."""

    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        current_budget = budget
        provider_calls = 0
        while True:
            current_budget = current_budget.with_provider_call()
            result = self._provider.generate(request)
            provider_calls += 1
            if isinstance(result, ProviderSuccess):
                return ResilientOutcome(
                    result=result,
                    provider_calls=provider_calls,
                    provider_retries=0,
                )
            return ResilientOutcome(
                result=result,
                provider_calls=provider_calls,
                provider_retries=0,
                terminal_failure=FailureClassifier.classify(result),
            )
