"""Global test configuration and fixtures."""

from collections.abc import AsyncGenerator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from structured_output_gateway.api.dependencies import set_provider, set_repository
from structured_output_gateway.domain.registry import SchemaRegistry, create_default_registry
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.main import create_app


@pytest.fixture
def test_registry() -> SchemaRegistry:
    return create_default_registry()


@pytest.fixture
def in_memory_repo() -> InMemoryGenerationRepository:
    return InMemoryGenerationRepository()


@pytest.fixture
def mock_provider() -> MockProvider:
    return MockProvider()


@pytest.fixture
def app(mock_provider: MockProvider, in_memory_repo: InMemoryGenerationRepository) -> FastAPI:
    set_provider(mock_provider)
    set_repository(in_memory_repo)
    return create_app()


@pytest.fixture
async def async_client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer sk-gateway-demo-key-12345"}
