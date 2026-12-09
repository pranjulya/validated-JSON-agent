"""API integration tests for all HTTP endpoints."""

import pytest
from httpx import AsyncClient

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


def _counter_sample(text: str, name: str, labels: dict[str, str]) -> float | None:
    """Return one Prometheus counter sample, or None when that series is absent."""
    label_text = ",".join(f'{key}="{value}"' for key, value in sorted(labels.items()))
    prefix = f"{name}{{{label_text}}} "
    for line in text.splitlines():
        if line.startswith(prefix):
            return float(line[len(prefix) :].split()[0])
    return None


@pytest.mark.asyncio
async def test_metrics_exposes_and_records_structured_generation_counters(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """/metrics must publish the gateway collectors and move them when a request is served."""
    # Starlette redirects the mount path to /metrics/; the exposition is the target.
    before = await async_client.get("/metrics", follow_redirects=True)
    assert before.status_code == 200
    assert "structured_generation_requests_total" in before.text
    assert "structured_generation_provider_calls_total" in before.text
    assert "structured_generation_validation_failures_total" in before.text
    assert "structured_generation_repairs_total" in before.text
    assert "structured_generation_latency_seconds" in before.text

    success_labels = {"schema": "customer_profile", "status": "success", "version": "1"}
    provider_labels = {"model": "default", "outcome": "success", "provider": "default"}
    requests_before = (
        _counter_sample(before.text, "structured_generation_requests_total", success_labels) or 0.0
    )
    provider_before = (
        _counter_sample(before.text, "structured_generation_provider_calls_total", provider_labels)
        or 0.0
    )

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

    after = await async_client.get("/metrics", follow_redirects=True)
    assert after.status_code == 200
    requests_after = _counter_sample(
        after.text, "structured_generation_requests_total", success_labels
    )
    provider_after = _counter_sample(
        after.text, "structured_generation_provider_calls_total", provider_labels
    )
    assert requests_after == requests_before + 1.0
    assert provider_after == provider_before + 1.0


@pytest.mark.asyncio
async def test_demo_provider_serves_invoice_example_from_readme(
    auth_headers: dict[str, str],
) -> None:
    from httpx import ASGITransport

    from structured_output_gateway.api.dependencies import set_provider
    from structured_output_gateway.infrastructure.providers.demo_provider import DemoProvider
    from structured_output_gateway.main import create_app

    set_provider(DemoProvider())
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        text = (
            "Invoice INV-9021 issued on 2026-08-20 in USD. Items: 3x Cloud Server at $40.00 each "
            "($120.00), 1x Setup Fee at $50.00 ($50.00). Subtotal $170.00, Tax $17.00, Total $187.00."
        )
        resp = await client.post(
            "/v1/generations",
            headers=auth_headers,
            json={"schema_name": "invoice_extraction", "schema_version": "1", "input": text},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["total"] == "187.00"
        assert resp.json()["data"]["invoice_number"] == "INV-9021"

        resp = await client.post(
            "/v1/generations",
            headers=auth_headers,
            json={"schema_name": "customer_profile", "schema_version": "1", "input": "no data"},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_RETRY_EXHAUSTED"
