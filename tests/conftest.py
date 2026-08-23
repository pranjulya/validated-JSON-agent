import pytest
from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test", api_keys=("k",), _env_file=None)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
