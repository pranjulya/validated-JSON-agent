from __future__ import annotations

from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.domain.registry import Lifecycle, RegistryBuilder
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validators.customer_profile_v1 import (
    CustomerProfileV1Validator,
)
from structured_output_gateway.main import create_app


class _Probe(CanonicalModel):
    """Probe."""

    x: str


def _client(api_keys: tuple[str, ...] = ("k",), registry: object | None = None) -> TestClient:
    settings = Settings(api_keys=api_keys, environment="test", _env_file=None)
    return TestClient(create_app(settings, registry=registry))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_live_no_auth() -> None:
    client = _client()
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_v1_schemas_no_header_401() -> None:
    client = _client()
    response = client.get("/v1/schemas")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "AUTHENTICATION_FAILED"
    assert body["error"]["retryable"] is False
    assert "request_id" in body["error"]
    assert response.headers.get("X-Request-ID")


def test_v1_schemas_wrong_key_401() -> None:
    client = _client()
    response = client.get("/v1/schemas", headers=_auth("wrong"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_FAILED"


def test_v1_schemas_success() -> None:
    client = _client()
    response = client.get("/v1/schemas", headers=_auth("k"))
    assert response.status_code == 200
    data = response.json()
    assert "schemas" in data
    assert len(data["schemas"]) == 3
    names = [item["name"] for item in data["schemas"]]
    assert names == sorted(names)
    for item in data["schemas"]:
        assert item["versions"] == ["1"]
        assert item["latest_version"] == "1"
        assert item["lifecycles"] == {"1": "active"}
    assert response.headers.get("X-Request-ID")


def test_detail_success() -> None:
    client = _client()
    response = client.get("/v1/schemas/customer_profile/versions/1", headers=_auth("k"))
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "customer_profile"
    assert body["version"] == "1"
    assert body["lifecycle"] == "active"
    assert "json_schema" in body
    assert "examples" in body
    assert body["examples"][0]["name"] == "John Smith"
    assert "provider_schema" not in body
    assert "validator" not in body
    assert response.headers.get("X-Request-ID")


def test_detail_unknown_404() -> None:
    client = _client()
    response = client.get("/v1/schemas/nope/versions/1", headers=_auth("k"))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SCHEMA_NOT_FOUND"
    assert response.headers.get("X-Request-ID")


def test_detail_wrong_version_404() -> None:
    client = _client()
    response = client.get("/v1/schemas/customer_profile/versions/9", headers=_auth("k"))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SCHEMA_NOT_FOUND"


def test_detail_disabled_409() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="1",
        model_type=_Probe,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    builder.add(
        name="customer_profile",
        version="1",
        model_type=CustomerProfileV1,
        lifecycle=Lifecycle.active,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    client = _client(registry=registry)
    response = client.get("/v1/schemas/probe/versions/1", headers=_auth("k"))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCHEMA_VERSION_DISABLED"


def test_post_generations_still_404() -> None:
    client = _client()
    response = client.post("/v1/generations", headers=_auth("k"), json={})
    assert response.status_code == 404


def test_envelope_never_leaks_key_material() -> None:
    client = _client()
    response = client.get("/v1/schemas", headers=_auth("super-secret-key-value"))
    body = response.text
    assert "super-secret-key-value" not in body
    assert "k" not in body or response.status_code == 401  # allow 'k' only as code char
