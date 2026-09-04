"""Scriptable mock provider for deterministic testing and offline demo."""

from collections.abc import Sequence

from structured_output_gateway.domain.types import UsageMetrics
from structured_output_gateway.ports.provider import (
    LLMProviderPort,
    ProviderRequest,
    ProviderResponse,
)


class MockProvider(LLMProviderPort):
    """Mock provider supporting scripted sequential responses."""

    def __init__(self, responses: Sequence[ProviderResponse | Exception] | None = None) -> None:
        self._queue: list[ProviderResponse | Exception] = list(responses or [])
        self.recorded_requests: list[ProviderRequest] = []

    def queue_response(self, response: ProviderResponse | Exception) -> None:
        self._queue.append(response)

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        self.recorded_requests.append(request)

        if not self._queue:
            # Default fallback mock response
            return ProviderResponse(
                success=True,
                raw_text='{"name": "Test User", "email": "test@example.com", "age": 30}',
                finish_reason="stop",
                provider_request_id="mock_req_123",
                usage=UsageMetrics(input_tokens=100, output_tokens=35, latency_ms=120.0),
            )

        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
