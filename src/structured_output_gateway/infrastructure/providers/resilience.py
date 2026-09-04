"""Resilience wrapper for LLM provider transient retries with exponential backoff."""

import asyncio
import random

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.ports.provider import (
    LLMProviderPort,
    ProviderRequest,
    ProviderResponse,
)

TRANSIENT_CODES = {
    FailureCode.PROVIDER_RATE_LIMIT,
    FailureCode.PROVIDER_TIMEOUT,
    FailureCode.PROVIDER_UNAVAILABLE,
}


class ResilientProviderWrapper(LLMProviderPort):
    """Wraps any LLMProviderPort with bounded transient retry resilience."""

    def __init__(
        self,
        inner_provider: LLMProviderPort,
        max_transient_retries: int = 2,
        base_delay_seconds: float = 0.5,
        max_delay_seconds: float = 4.0,
    ) -> None:
        self._inner = inner_provider
        self._max_retries = max_transient_retries
        self._base_delay = base_delay_seconds
        self._max_delay = max_delay_seconds

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        attempts = 0
        last_response: ProviderResponse | None = None

        while attempts <= self._max_retries:
            attempts += 1
            response = await self._inner.generate(request)
            last_response = response

            if response.success:
                return response

            if response.failure_code not in TRANSIENT_CODES:
                return response

            if attempts > self._max_retries:
                break

            # Calculate jittered exponential backoff
            delay = min(self._max_delay, self._base_delay * (2 ** (attempts - 1)))
            jitter = random.uniform(0.0, 0.2 * delay)
            await asyncio.sleep(delay + jitter)

        assert last_response is not None
        return last_response
