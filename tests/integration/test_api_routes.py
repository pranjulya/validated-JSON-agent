"""API integration tests for all HTTP endpoints."""

import hashlib
import json

import pytest
from httpx import AsyncClient

from structured_output_gateway.api.dependencies import get_repository, get_settings
from structured_output_gateway.api.routes.generations import GenerationRequestBody
from structured_output_gateway.infrastructure.persistence.encryption import PayloadEncryptor
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.ports.provider import ProviderResponse


def _request_hash(payload: dict[str, str]) -> str:
    """Match the route's canonical request hash, including model defaults."""
    body = GenerationRequestBody.model_validate(payload)
    canonical = json.dumps(body.model_dump(), sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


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
    # Tests override persistence with the in-memory repository. Readiness
    # must name that backend instead of claiming a database connection.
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
@pytest.mark.parametrize(
    "schema_name,schema_version",
    [
        ("   ", "1"),
        ("customer_profile", "0"),
        ("customer_profile", "not-a-version"),
    ],
)
async def test_generation_rejects_invalid_schema_identifiers(
    async_client: AsyncClient,
    auth_headers: dict[str, str],
    schema_name: str,
    schema_version: str,
) -> None:
    resp = await async_client.post(
        "/v1/generations",
        headers=auth_headers,
        json={
            "schema_name": schema_name,
            "schema_version": schema_version,
            "input": "A valid non-empty input.",
        },
    )

    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"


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
async def test_idempotency_not_shared_across_api_keys(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    in_memory_repo: InMemoryGenerationRepository,
) -> None:
    """Keys that share an 8-character prefix must not share a replay or audit id."""
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Diana Prince", "email": "diana@themyscira.com", "age": 28}',
        )
    )

    payload = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
    }
    demo_headers = {
        "Authorization": "Bearer sk-gateway-demo-key-12345",
        "Idempotency-Key": "same-key",
    }
    prod_headers = {
        "Authorization": "Bearer sk-gateway-prod-key-67890",
        "Idempotency-Key": "same-key",
    }

    first = await async_client.post("/v1/generations", headers=demo_headers, json=payload)
    assert first.status_code == 200
    assert first.json()["data"]["email"] == "bruce@wayne.com"
    assert len(mock_provider.recorded_requests) == 1

    second = await async_client.post("/v1/generations", headers=prod_headers, json=payload)
    assert second.status_code == 200
    assert second.headers.get("X-Idempotent-Replay") != "true"
    assert len(mock_provider.recorded_requests) == 2
    assert second.json()["data"]["email"] == "diana@themyscira.com"

    client_ids = {row["client_id"] for row in in_memory_repo.requests.values()}
    assert len(client_ids) == 2
    assert "client_sk-gatew" not in client_ids


@pytest.mark.asyncio
async def test_idempotency_different_body_is_not_replayed(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    auth_headers: dict[str, str],
) -> None:
    """A different body with the same idempotency key must not return the cached extraction."""
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )
    headers = {**auth_headers, "Idempotency-Key": "conflict-key"}
    original = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
    }
    other = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Selina Kyle, email selina@gotham.com",
    }

    first = await async_client.post("/v1/generations", headers=headers, json=original)
    assert first.status_code == 200

    second = await async_client.post("/v1/generations", headers=headers, json=other)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert second.headers.get("X-Idempotent-Replay") != "true"
    assert "bruce@wayne.com" not in second.text
    assert len(mock_provider.recorded_requests) == 1


@pytest.mark.asyncio
async def test_idempotency_body_is_bound_to_cached_payload(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    in_memory_repo: InMemoryGenerationRepository,
    auth_headers: dict[str, str],
) -> None:
    """Rewriting the stored request hash must not replay another body's extraction."""
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )
    original = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
    }
    other = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Selina Kyle, email selina@gotham.com",
    }
    headers = {**auth_headers, "Idempotency-Key": "bind-body"}

    first = await async_client.post("/v1/generations", headers=headers, json=original)
    assert first.status_code == 200
    assert len(in_memory_repo.idempotency_store) == 1

    record = next(iter(in_memory_repo.idempotency_store.values()))
    record.request_hash = _request_hash(other)

    replay = await async_client.post("/v1/generations", headers=headers, json=other)
    assert replay.status_code == 500
    assert replay.json()["error"]["code"] == "INTERNAL_ERROR"
    assert replay.headers.get("X-Idempotent-Replay") != "true"
    assert "bruce@wayne.com" not in replay.text


@pytest.mark.asyncio
async def test_unbound_idempotency_ciphertext_is_not_replayed(
    async_client: AsyncClient,
    mock_provider: MockProvider,
    in_memory_repo: InMemoryGenerationRepository,
    auth_headers: dict[str, str],
) -> None:
    """A blob encrypted under the same key but not for this request must not replay."""
    mock_provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )
    payload = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
    }
    headers = {**auth_headers, "Idempotency-Key": "bind-cipher"}

    first = await async_client.post("/v1/generations", headers=headers, json=payload)
    assert first.status_code == 200
    assert len(in_memory_repo.idempotency_store) == 1

    stolen = json.dumps(
        {
            "request_id": "req_stolen",
            "schema_name": "customer_profile",
            "schema_version": "1",
            "status": "success",
            "data": {"name": "Stolen", "email": "stolen@evil.com", "age": 1},
            "metadata": {},
        }
    )
    record = next(iter(in_memory_repo.idempotency_store.values()))
    record.encrypted_response = PayloadEncryptor(get_settings().idempotency_encryption_key).encrypt(
        stolen
    )

    replay = await async_client.post("/v1/generations", headers=headers, json=payload)
    assert replay.status_code == 500
    assert replay.json()["error"]["code"] == "INTERNAL_ERROR"
    assert replay.headers.get("X-Idempotent-Replay") != "true"
    assert "stolen@evil.com" not in replay.text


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
