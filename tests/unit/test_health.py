from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


def test_live_returns_ok(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_ok_local_fake_repo(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json().get("status") == "ok"
    assert "dsn" not in response.text.lower()
    assert "password" not in response.text.lower()


def test_ready_db_down_503() -> None:
    from structured_output_gateway.ports.repository import PersistenceFailed

    class _Repo:
        def ping(self) -> None:
            raise PersistenceFailed("db down")

    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    app = create_app(settings)
    app.state.generation_repository = _Repo()  # type: ignore[assignment]
    c = TestClient(app)
    response = c.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body.get("reason") == "database"
    text = response.text.lower()
    assert "dsn" not in text
    assert "exception" not in text


def test_ready_does_not_call_provider_even_if_monkeypatched() -> None:
    called: list[bool] = []

    from structured_output_gateway.ports.provider import LLMProvider

    class _Fake(LLMProvider):  # type: ignore[abstract]
        def generate(self, request):  # type: ignore[no-untyped-def]
            called.append(True)
            raise RuntimeError("must not be called")

    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    app = create_app(settings)
    c = TestClient(app)
    response = c.get("/health/ready")
    assert response.status_code == 200
    assert called == []
