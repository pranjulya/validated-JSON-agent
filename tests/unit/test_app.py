from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


def test_create_app_uses_settings_title() -> None:
    app = create_app(Settings(app_name="gateway-test", environment="test", _env_file=None))
    assert app.title == "gateway-test"


def test_production_hides_docs() -> None:
    app = create_app(Settings(environment="production", _env_file=None))
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_non_production_exposes_docs() -> None:
    client = TestClient(create_app(Settings(environment="local", _env_file=None)))
    assert client.get("/openapi.json").status_code == 200


def test_no_generation_route_yet(client: TestClient) -> None:
    assert client.post("/v1/generations", json={}).status_code == 404
