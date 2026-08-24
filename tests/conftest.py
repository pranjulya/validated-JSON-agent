import os
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("GATEWAY_API_KEYS", "test-suite-key")

if TYPE_CHECKING:
    from structured_output_gateway.config import Settings


@pytest.fixture
def settings() -> "Settings":
    from structured_output_gateway.config import Settings

    return Settings(environment="test", api_keys=("k",), _env_file=None)


@pytest.fixture
def client(settings: "Settings") -> TestClient:
    from structured_output_gateway.main import create_app

    return TestClient(create_app(settings))
