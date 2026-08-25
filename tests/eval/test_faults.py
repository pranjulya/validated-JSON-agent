from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from structured_output_gateway.application.structured_generation import StructuredGenerationService
from structured_output_gateway.config import Settings
from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.classifier import PersistenceFailed as DomainPersistenceFailed
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.registry import build_default_registry
from structured_output_gateway.main import create_app
from structured_output_gateway.ports.provider import ProviderError, ProviderErrorKind
from structured_output_gateway.ports.repository import (
    PersistenceFailed,
    RequestMetadata,
    SuccessMetadata,
)
from tests.eval.helpers import (
    RepeatProvider,
    SequenceIds,
    SystemClock,
    auth,
    eval_client,
    load_golden_cases,
    success_from_case,
)

PASS_CASE = next(
    c
    for _, c in load_golden_cases()
    if c["schema_name"] == "customer_profile" and c["expect_layer"] == "pass"
)


class _FailingRecordRepo:
    def record_request(self, metadata: RequestMetadata) -> None:
        del metadata
        raise PersistenceFailed("database unavailable")

    def complete_success(self, metadata: SuccessMetadata) -> None:
        del metadata


class _FailingCompleteRepo:
    def record_request(self, metadata: RequestMetadata) -> None:
        del metadata

    def complete_success(self, metadata: SuccessMetadata) -> None:
        del metadata
        raise PersistenceFailed("database unavailable")

    def complete_failure(self, metadata: object) -> None:
        del metadata


def _service(provider: RepeatProvider) -> StructuredGenerationService:
    return StructuredGenerationService(
        registry=build_default_registry(),
        provider=provider,
        clock=SystemClock(),
        id_factory=SequenceIds(),
        max_validation_repairs=2,
    )


def test_db_down_on_received_is_fail_closed() -> None:
    provider = RepeatProvider(success_from_case(PASS_CASE))
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    app = create_app(settings, generation_service=_service(provider))
    app.state.generation_repository = _FailingRecordRepo()
    client = TestClient(app)
    resp = client.post(
        "/v1/generations",
        headers=auth(),
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": PASS_CASE["input"],
        },
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == FailureCode.PERSISTENCE_ERROR
    assert "data" not in body
    assert provider.calls == 0


def test_db_down_after_trusted_result_does_not_return_payload() -> None:
    provider = RepeatProvider(success_from_case(PASS_CASE))
    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    app = create_app(settings, generation_service=_service(provider))
    app.state.generation_repository = _FailingCompleteRepo()
    client = TestClient(app)
    resp = client.post(
        "/v1/generations",
        headers=auth(),
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": PASS_CASE["input"],
        },
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == FailureCode.PERSISTENCE_ERROR
    assert "data" not in body
    assert "john@example.com" not in resp.text


def test_timeout_then_unavailable_map_to_provider_failures() -> None:
    timeout_client = eval_client(
        RepeatProvider(ProviderError(ProviderErrorKind.timeout, detail="sdk_timeout"))
    )
    resp = timeout_client.post(
        "/v1/generations",
        headers=auth(),
        json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi valid"},
    )
    assert resp.status_code in {504, 503}
    assert resp.json()["error"]["code"] in {
        FailureCode.PROVIDER_TIMEOUT,
        FailureCode.PROVIDER_RETRY_EXHAUSTED,
        FailureCode.DEADLINE_EXCEEDED,
    }

    down_client = eval_client(
        RepeatProvider(ProviderError(ProviderErrorKind.unavailable, detail="sdk_connection"))
    )
    resp2 = down_client.post(
        "/v1/generations",
        headers=auth(),
        json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi valid"},
    )
    assert resp2.status_code == 503
    assert resp2.json()["error"]["code"] in {
        FailureCode.PROVIDER_UNAVAILABLE,
        FailureCode.PROVIDER_RETRY_EXHAUSTED,
    }


def test_rate_limit_429_maps_without_payload() -> None:
    client = eval_client(
        RepeatProvider(ProviderError(ProviderErrorKind.rate_limit, detail="http_429"))
    )
    resp = client.post(
        "/v1/generations",
        headers=auth(),
        json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi valid"},
    )
    assert "data" not in resp.json()
    assert resp.json()["error"]["code"] in {
        FailureCode.PROVIDER_RATE_LIMIT,
        FailureCode.PROVIDER_RETRY_EXHAUSTED,
    }


def test_exporter_down_does_not_fail_generate(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("otlp exporter down")

    monkeypatch.setattr(
        "structured_output_gateway.infrastructure.observability.adapter.OtelTelemetry.emit",
        _boom,
    )
    client = eval_client(RepeatProvider(success_from_case(PASS_CASE)))
    resp = client.post(
        "/v1/generations",
        headers=auth(),
        json={
            "schema_name": "customer_profile",
            "schema_version": "1",
            "input": PASS_CASE["input"],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "success"


def test_domain_and_repo_persistence_failed_are_both_classified() -> None:
    assert (
        FailureClassifier.classify(DomainPersistenceFailed()).code is FailureCode.PERSISTENCE_ERROR
    )
    assert (
        FailureClassifier.classify(PersistenceFailed("down")).code is FailureCode.PERSISTENCE_ERROR
    )
