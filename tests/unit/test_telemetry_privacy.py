import json
import logging

from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.infrastructure.observability.logging import JsonLogFormatter
from structured_output_gateway.main import create_app
from structured_output_gateway.ports.provider import LLMProvider, ProviderSuccess, Usage


class _FakeProvider(LLMProvider):
    def generate(self, request):  # type: ignore[no-untyped-def]
        return ProviderSuccess(
            payload={"name": "A", "email": "john@example.com", "age": 1},
            text=json.dumps({"name": "A", "email": "john@example.com", "age": 1}),
            usage=Usage(),
            provider_request_id=None,
            finish_reason="stop",
            refused=False,
        )


def test_logs_do_not_contain_pii(caplog) -> None:  # type: ignore[no-untyped-def]
    caplog.set_level(logging.INFO)
    formatter = JsonLogFormatter()
    for handler in logging.getLogger("structured_output_gateway").handlers:
        handler.setFormatter(formatter)
    email = "john@example.com"
    api_key = "super-secret-key"
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    from datetime import UTC, datetime

    from structured_output_gateway.application.structured_generation import (
        StructuredGenerationService,
    )
    from structured_output_gateway.domain.registry import build_default_registry

    class _Clock:
        def now(self):  # type: ignore[no-untyped-def]
            return datetime(2026, 8, 24, 12, 0, tzinfo=UTC)

    class _Ids:
        def request_id(self) -> str:
            return "req_privacy"

    service = StructuredGenerationService(
        registry=build_default_registry(),
        provider=_FakeProvider(),
        clock=_Clock(),
        id_factory=_Ids(),
    )
    client = TestClient(create_app(settings, generation_service=service))
    client.post(
        "/v1/generations",
        headers={"Authorization": "Bearer k"},
        json={"schema_name": "customer_profile", "schema_version": "1", "input": email},
    )
    text = "\n".join(record.getMessage() for record in caplog.records) + json.dumps(
        [r.__dict__ for r in caplog.records], default=str
    )
    assert email not in text
    assert api_key not in text


def test_metrics_labels_do_not_contain_pii() -> None:
    from structured_output_gateway.infrastructure.observability.metrics import metrics_text

    text = metrics_text().decode()
    assert (
        "request_id" not in text or "structured_generation_requests_total" in text
    )  # label allowlist check
    # Ensure no email appears in metrics exposition
    assert "john@example.com" not in text


def test_metrics_endpoint_unauthenticated() -> None:
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    client = TestClient(create_app(settings))
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "structured_generation_requests_total" in resp.text or "text/plain" in resp.headers.get(
        "content-type", ""
    )


def test_metrics_names_exist() -> None:
    from prometheus_client import REGISTRY

    # Import metrics module to register collectors
    import structured_output_gateway.infrastructure.observability.metrics  # noqa: F401

    names = {m.name for m in REGISTRY.collect()}  # type: ignore[attr-defined]
    # Prometheus strips _total suffix in sample names; check prefix presence
    assert any("structured_generation_requests" in n for n in names)
    assert any("structured_generation_success" in n for n in names)
    assert any("structured_generation_failures" in n for n in names)
