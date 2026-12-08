"""API integration tests for all HTTP endpoints."""

import pytest
from httpx import AsyncClient

from structured_output_gateway.api.dependencies import get_repository
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.ports.provider import ProviderResponse


@pytest.mark.asyncio
async def test_health_live_endpoint(async_client: AsyncClient) -> None:
    resp = await async_client.get("/health/live")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "alive"


@pytest.mark.asyncio
async def test_health_ready_endpoint(async_client: AsyncClient) -> None:
    resp = await async_client.get("/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["schemas_loaded"] >= 3


@pytest.mark.asyncio
async def test_health_ready_reports_in_memory_backend_honestly(
    async_client: AsyncClient,
) -> None:
    # Default and test wiring both use the in-memory repository. A dead
    # DATABASE_URL is never consulted, so readiness must not claim a database.
    assert isinstance(get_repository(), InMemoryGenerationRepository)

    resp = await async_client.get("/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["schemas_loaded"] >= 3
    assert data["database"] == "in_memory"


@pytest.mark.asyncio
async def test_schemas_discovery_unauthorized_without_token(async_client: AsyncClient) -> None:
    resp = await async_client.get("/v1/schemas")
    assert resp.status_code == 401
    data = resp.json()
    assert data["error"]["code"] == "AUTHENTICATION_FAILED"


@pytest.mark.asyncio
async def test_schemas_discovery_authorized(
    async_client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    resp = await async_client.get("/v1/schemas", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "schemas" in data
    assert len(data["schemas"]) >= 3


@pytest.mark.asyncio
async def test_schema_version_details(
    async_client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    resp = await async_client.get("/v1/schemas/customer_profile/versions/1", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["schema_name"] == "customer_profile"
    assert data["schema_version"] == "1"
    assert "json_schema" in data


@pytest.mark.asyncio
async def test_generation_success(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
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
        },
    )

    assert resp.status_code == 200
    assert "X-Request-ID" in resp.headers
    data = resp.json()
    assert data["status"] == "success"
    assert data["data"]["name"] == "Bruce Wayne"
    assert data["data"]["email"] == "bruce@wayne.com"


@pytest.mark.asyncio
async def test_generation_idempotency_replay(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Clark Kent", "email": "clark@dailyplanet.com", "age": 32}',
        )
    )

    headers = {**auth_headers, "Idempotency-Key": "idemp-key-9999"}
    payload = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Clark Kent, 32, clark@dailyplanet.com",
    }

    # First execution
    resp1 = await async_client.post("/v1/generations", headers=headers, json=payload)
    assert resp1.status_code == 200

    # Second execution with same key and payload: returns cached response
    resp2 = await async_client.post("/v1/generations", headers=headers, json=payload)
    assert resp2.status_code == 200
    assert resp2.headers.get("X-Idempotent-Replay") == "true"
    assert resp2.json()["data"]["name"] == "Clark Kent"
