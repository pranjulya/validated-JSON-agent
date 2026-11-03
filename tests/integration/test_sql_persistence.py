"""DATABASE_URL other than in-memory must route audit writes to the SQL repository."""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from structured_output_gateway.api import dependencies
from structured_output_gateway.infrastructure.persistence.database import Database
from structured_output_gateway.infrastructure.persistence.models import (
    GenerationAttemptModel,
    GenerationRequestModel,
)
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.main import create_app
from structured_output_gateway.ports.provider import ProviderResponse


@pytest.fixture
async def sql_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Database, None]:
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'gateway.db'}")
    monkeypatch.setattr(dependencies, "_repository", None)
    monkeypatch.setattr(dependencies, "_database", database)
    yield database
    await database.dispose()


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    dependencies.set_provider(mock)
    return mock


@pytest.mark.asyncio
async def test_generation_is_persisted_to_sql(
    sql_database: Database, provider: MockProvider, auth_headers: dict[str, str]
) -> None:
    provider.queue_response(
        ProviderResponse(
            success=True,
            raw_text='{"name": "Bruce Wayne", "email": "bruce@wayne.com", "age": 35}',
        )
    )
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client,
    ):
        ready = await client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["persistence"] == "sql"
        assert ready.json()["database"] == "connected"

        resp = await client.post(
            "/v1/generations",
            headers=auth_headers,
            json={
                "schema_name": "customer_profile",
                "schema_version": "1",
                "input": "Bruce Wayne is 35 years old, email bruce@wayne.com",
            },
        )
        assert resp.status_code == 200, resp.text

    async with sql_database.sessions() as session:
        status = (await session.execute(select(GenerationRequestModel.status))).scalars().all()
        attempts = await session.scalar(select(func.count()).select_from(GenerationAttemptModel))
    assert status == ["SUCCEEDED"]
    assert attempts == 1


@pytest.mark.asyncio
async def test_readiness_reports_in_memory_backend(async_client: AsyncClient) -> None:
    data = (await async_client.get("/health/ready")).json()
    assert data["persistence"] == "in_memory"
    assert data["database"] == "not_configured"
