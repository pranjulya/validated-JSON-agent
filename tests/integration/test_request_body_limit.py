"""The payload limit must cover the whole request body, not only the input field."""

import pytest
from httpx import AsyncClient

from structured_output_gateway.api.dependencies import get_settings
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.ports.provider import ProviderResponse


@pytest.mark.asyncio
async def test_extra_field_larger_than_payload_limit_is_rejected(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """A short input plus a huge ignored field must not bypass the body limit.

    The route measures ``body.input`` only after Pydantic has parsed the JSON.
    Extra fields are dropped, so a large ``padding`` value is accepted unless the
    raw request body is limited first.
    """
    settings = get_settings()
    # Well above the 100 KiB input limit, matching the reported oversized field.
    padding = "p" * (settings.max_payload_bytes + 50_000)
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )

    resp = await async_client.post(
        "/v1/generations",
        headers=auth_headers,
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
            "padding": padding,
        },
    )

    assert resp.status_code == 413
    assert padding not in resp.text
    assert mock_provider.recorded_requests == []


@pytest.mark.asyncio
async def test_oversized_schema_name_is_rejected_as_body_limit(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """A huge schema name is part of the raw body and must not be looked up."""
    settings = get_settings()
    schema_name = "n" * (settings.max_payload_bytes + 50_000)

    resp = await async_client.post(
        "/v1/generations",
        headers=auth_headers,
        json={
            "schema_name": schema_name,
            "schema_version": "1",
            "input": "short input",
        },
    )

    assert resp.status_code == 413
    assert schema_name not in resp.text
    assert mock_provider.recorded_requests == []


@pytest.mark.asyncio
async def test_input_at_payload_limit_is_accepted(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """The envelope allowance must still leave room for a maximum-sized input."""
    settings = get_settings()
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )

    resp = await async_client.post(
        "/v1/generations",
        headers=auth_headers,
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": "a" * settings.max_payload_bytes,
        },
    )

    assert resp.status_code == 200
    assert len(mock_provider.recorded_requests) == 1


@pytest.mark.asyncio
async def test_input_one_byte_over_payload_limit_is_rejected(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """The decoded input field stays capped even when the raw body still fits."""
    settings = get_settings()

    resp = await async_client.post(
        "/v1/generations",
        headers=auth_headers,
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": "a" * (settings.max_payload_bytes + 1),
        },
    )

    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert mock_provider.recorded_requests == []
