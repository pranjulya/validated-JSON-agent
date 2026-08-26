import json

import pytest
from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app


def test_production_rejects_placeholder_key() -> None:
    with pytest.raises(ValueError, match="placeholder|too-short"):
        create_app(Settings(environment="production", api_keys=("dev-local-key",), _env_file=None))


def test_production_rejects_short_key() -> None:
    with pytest.raises(ValueError, match="too-short|placeholder"):
        create_app(Settings(environment="production", api_keys=("short",), _env_file=None))


def test_production_docs_off_and_no_traceback(caplog) -> None:  # type: ignore[no-untyped-def]
    settings = Settings(
        environment="production",
        api_keys=("a" * 16,),
        _env_file=None,
        database_url="postgresql+psycopg://u:p@localhost/db",
        input_hmac_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        idempotency_encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    )
    app = create_app(settings)

    @app.get("/boom")
    def _boom():  # type: ignore[no-untyped-def]
        raise RuntimeError("secret-token-xyz")

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/boom")
    assert resp.status_code == 500
    body = resp.json()
    assert "secret-token-xyz" not in json.dumps(body)
    assert body["error"]["code"] == "INTERNAL_ERROR"


def test_secure_headers() -> None:
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    client = TestClient(create_app(settings))
    resp = client.get("/health/live")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"


def test_metrics_gate_production() -> None:
    settings = Settings(
        environment="production",
        api_keys=("a" * 16,),
        _env_file=None,
        database_url="postgresql+psycopg://u:p@localhost/db",
        input_hmac_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        idempotency_encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
    )
    app = create_app(settings)
    client = TestClient(app)
    # No token configured -> 404
    assert client.get("/metrics").status_code == 404
    # With token, unauthenticated -> 401 or 404 depending on implementation; ensure not 200 without token
    settings2 = Settings(
        environment="production",
        api_keys=("a" * 16,),
        _env_file=None,
        database_url="postgresql+psycopg://u:p@localhost/db",
        input_hmac_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        idempotency_encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        metrics_token="tok1234567890123456",
    )
    app2 = create_app(settings2)
    client2 = TestClient(app2)
    assert client2.get("/metrics").status_code == 401
    assert (
        client2.get("/metrics", headers={"Authorization": "Bearer tok1234567890123456"}).status_code
        == 200
    )


def test_allowlist_forbidden() -> None:
    from datetime import UTC, datetime

    from structured_output_gateway.application.structured_generation import (
        StructuredGenerationService,
    )
    from structured_output_gateway.domain.registry import build_default_registry
    from structured_output_gateway.ports.provider import LLMProvider, ProviderSuccess, Usage

    class _Fake(LLMProvider):
        calls = 0

        def generate(self, request):  # type: ignore[no-untyped-def]
            _Fake.calls += 1
            return ProviderSuccess(
                payload={"name": "A", "email": "a@b.co", "age": 1},
                text=None,
                usage=Usage(),
                provider_request_id=None,
                finish_reason="stop",
                refused=False,
            )

    class _Clock:
        def now(self):  # type: ignore[no-untyped-def]
            return datetime(2026, 8, 24, 12, 0, tzinfo=UTC)

    class _Ids:
        def request_id(self) -> str:
            return "req_allow"

    settings = Settings(
        environment="test",
        api_keys=("k",),
        _env_file=None,
        schema_allowlist={"k": ("customer_profile:1",)},
    )
    fake = _Fake()
    svc = StructuredGenerationService(
        registry=build_default_registry(), provider=fake, clock=_Clock(), id_factory=_Ids()
    )
    client = TestClient(create_app(settings, generation_service=svc))
    # Allowed schema
    assert (
        client.post(
            "/v1/generations",
            headers={"Authorization": "Bearer k"},
            json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi"},
        ).status_code
        == 200
    )
    # Disallowed schema: must be the catalog FORBIDDEN envelope and must NOT
    # have invoked the provider (allowlist is enforced before generation).
    resp = client.post(
        "/v1/generations",
        headers={"Authorization": "Bearer k"},
        json={"schema_name": "invoice_extraction", "schema_version": "1", "input": "hi"},
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["error"]["code"] == "FORBIDDEN"
    assert fake.calls == 1  # only the allowed customer_profile call happened


def test_v1_response_headers() -> None:
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    client = TestClient(create_app(settings))
    resp = client.post(
        "/v1/generations",
        headers={"Authorization": "Bearer k"},
        json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi"},
    )
    # Security headers and a stable request id must be present on /v1 responses;
    # the client's Authorization header must never be echoed back.
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert "X-Request-ID" in resp.headers
    assert "Authorization" not in resp.headers


def test_cors_applied_when_configured() -> None:
    settings = Settings(
        environment="test",
        api_keys=("k",),
        _env_file=None,
        cors_origins=("https://app.example.com",),
    )
    client = TestClient(create_app(settings))
    resp = client.options(
        "/v1/generations",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("Access-Control-Allow-Origin") == "https://app.example.com"
    # Never echo credentials; only the documented request headers.
    assert resp.headers.get("Access-Control-Allow-Credentials") != "true"


def test_cors_absent_when_unset() -> None:
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    client = TestClient(create_app(settings))
    resp = client.get("/health/live", headers={"Origin": "https://evil.example.com"})
    assert "Access-Control-Allow-Origin" not in resp.headers
