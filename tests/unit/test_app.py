import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


def test_create_app_uses_settings_title() -> None:
    app = create_app(
        Settings(app_name="gateway-test", environment="test", api_keys=("k",), _env_file=None)
    )
    assert app.title == "gateway-test"


def test_production_hides_docs() -> None:
    app = create_app(
        Settings(
            environment="production",
            api_keys=("a" * 16,),
            _env_file=None,
            database_url="postgresql+psycopg://user:pass@localhost/db",
            input_hmac_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
            idempotency_encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        )
    )
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_non_production_exposes_docs() -> None:
    client = TestClient(create_app(Settings(environment="local", api_keys=("k",), _env_file=None)))
    assert client.get("/openapi.json").status_code == 200


def test_empty_api_keys_fails_startup() -> None:
    import pytest

    with pytest.raises(ValueError, match="GATEWAY_API_KEYS"):
        create_app(Settings(api_keys=(), environment="test", _env_file=None))


def test_asgi_import_fails_when_api_key_allowlist_is_empty(tmp_path: Path) -> None:
    env = os.environ.copy()
    env.pop("API_KEYS", None)
    env.pop("GATEWAY_API_KEYS", None)
    repo_root = Path(__file__).resolve().parents[2]
    env["PYTHONPATH"] = str(repo_root / "src")

    result = subprocess.run(
        [sys.executable, "-c", "import structured_output_gateway.main"],
        check=False,
        capture_output=True,
        cwd=tmp_path,
        env=env,
        text=True,
    )

    assert result.returncode != 0
    assert "GATEWAY_API_KEYS must not be empty" in result.stderr


def test_api_keys_parsing_trims_and_drops_empty() -> None:
    settings = Settings(api_keys=(" a ", "b", ""), environment="test", _env_file=None)
    assert settings.api_keys == ("a", "b")


def test_no_generation_route_yet(client: TestClient) -> None:
    response = client.post(
        "/v1/generations", json={}
    )  # no auth -> 401 now that route exists in Phase 11
    assert response.status_code == 401


def test_create_app_without_openai_key() -> None:
    app = create_app(Settings(api_keys=("k",), environment="test", _env_file=None))
    assert getattr(app.state, "registry", None) is not None
