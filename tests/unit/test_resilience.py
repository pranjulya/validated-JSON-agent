"""Tests for transient provider retry behavior."""

import pytest

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.infrastructure.providers.resilience import ResilientProviderWrapper
from structured_output_gateway.ports.provider import ProviderRequest, ProviderResponse


@pytest.mark.asyncio
async def test_resilient_provider_retries_a_transient_failure() -> None:
    inner = MockProvider(
        responses=[
            ProviderResponse(success=False, failure_code=FailureCode.PROVIDER_UNAVAILABLE),
            ProviderResponse(success=True, raw_text='{"name": "Recovered"}'),
        ]
    )
    provider = ResilientProviderWrapper(
        inner, max_transient_retries=2, base_delay_seconds=0.0
    )

    response = await provider.generate(
        ProviderRequest(messages=[], provider_safe_schema={}, model_alias="default")
    )

    assert response.success is True
    assert len(inner.recorded_requests) == 2
