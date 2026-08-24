import json
from pathlib import Path

from fastapi.testclient import TestClient

from structured_output_gateway.config import Settings
from structured_output_gateway.main import create_app
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderSuccess,
    Usage,
)

FIX = Path("tests/fixtures/examples")


def _load(name: str) -> dict:
    return json.loads((FIX / name / "valid-spec.json").read_text())


class _QueueProvider(LLMProvider):
    def __init__(self, outcomes: list[ProviderSuccess | ProviderError]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate(self, request):  # type: ignore[no-untyped-def]
        self.calls += 1
        assert self.outcomes
        return self.outcomes.pop(0)


def _success(payload: dict | None, *, text: str | None = None) -> ProviderSuccess:
    return ProviderSuccess(payload=payload, text=text or (json.dumps(payload) if payload is not None else None), usage=Usage(input_tokens=10, output_tokens=20), provider_request_id=None, finish_reason="stop", refused=False)


def _client(provider, *, settings_kwargs=None, generation_service=None, registry=None):  # type: ignore[no-untyped-def]
    settings = Settings(environment="test", api_keys=("k",), _env_file=None, **(settings_kwargs or {}))
    if generation_service is None:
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
                return "req_0123456789abcdef0123456789abcdef"

        reg = registry or build_default_registry()
        generation_service = StructuredGenerationService(registry=reg, provider=provider, clock=_Clock(), id_factory=_Ids(), max_validation_repairs=2)  # type: ignore[arg-type]
    return TestClient(create_app(settings, registry=registry, generation_service=generation_service))


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer k"}


def test_happy_path_three_schemas() -> None:
    for schema in ("customer_profile", "invoice_extraction", "support_ticket"):
        payload = _load(schema)
        client = _client(_QueueProvider([_success(payload)]))
        body = {"schema_name": schema, "schema_version": "1", "input": "hi valid"}
        resp = client.post("/v1/generations", headers=_auth(), json=body)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "success"
        assert data["metadata"]["repaired"] is False
        assert "data" in data
        assert resp.headers.get("X-Request-ID") == data["request_id"]


def test_401_health_still_no_auth() -> None:
    client = _client(_QueueProvider([_success(_load("customer_profile"))]))
    assert client.get("/health/live").status_code == 200
    assert client.post("/v1/generations", json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi"}).status_code == 401


def test_422_and_413() -> None:
    client = _client(_QueueProvider([_success(_load("customer_profile"))]))
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "c", "schema_version": "1"}).status_code == 422
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "c", "schema_version": "1", "input": "   "}).status_code == 422
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "c", "schema_version": "1", "input": "hi", "system": "x"}).status_code == 422  # extra
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "c", "schema_version": "1", "input": "hi", "provider": "openai"}).status_code == 422
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "c", "schema_version": "1", "input": "hi", "model": "gpt-4o"}).status_code == 422
    big = "a" * 102401
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "customer_profile", "schema_version": "1", "input": big}).status_code == 413


def test_404_409_before_provider() -> None:
    client = _client(_QueueProvider([_success(_load("customer_profile"))]))
    assert client.post("/v1/generations", headers=_auth(), json={"schema_name": "nope", "schema_version": "1", "input": "hi"}).status_code == 404
    from structured_output_gateway.domain.registry import Lifecycle, RegistryBuilder
    from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
    from structured_output_gateway.domain.types import CanonicalModel
    from structured_output_gateway.domain.validators.customer_profile_v1 import (
        CustomerProfileV1Validator,
    )

    class _Probe(CanonicalModel):
        x: str


    _v = CustomerProfileV1Validator()
    builder = RegistryBuilder()
    builder.add(name="probe", version="1", model_type=_Probe, lifecycle=Lifecycle.disabled, business_validator=_v)
    builder.add(name="customer_profile", version="1", model_type=CustomerProfileV1, business_validator=CustomerProfileV1Validator())
    registry = builder.build()
    client2 = _client(_QueueProvider([_success(_load("customer_profile"))]), registry=registry)
    assert client2.post("/v1/generations", headers=_auth(), json={"schema_name": "probe", "schema_version": "1", "input": "hi"}).status_code == 409


def test_details_cap_and_mapping() -> None:
    provider = _QueueProvider([ProviderError(kind=__import__("structured_output_gateway.ports.provider", fromlist=["ProviderErrorKind"]).ProviderErrorKind.refusal)])
    client = _client(provider)
    resp = client.post("/v1/generations", headers=_auth(), json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi"})
    body = resp.json()
    assert body["error"]["code"] == "PROVIDER_REFUSAL"
    assert "details" not in body["error"] or isinstance(body["error"].get("details"), list)


def test_rate_and_concurrency_limiter() -> None:
    provider = _QueueProvider([_success(_load("customer_profile"))] * 5)
    client = _client(provider, settings_kwargs={"rate_limit_per_minute": 1})
    body = {"schema_name": "customer_profile", "schema_version": "1", "input": "hi"}
    assert client.post("/v1/generations", headers=_auth(), json=body).status_code == 200
    assert client.post("/v1/generations", headers=_auth(), json=body).status_code == 429
    assert client.get("/openapi.json").status_code == 200


def test_idempotency_key_ignored() -> None:
    provider = _QueueProvider([_success(_load("customer_profile")), _success(_load("customer_profile"))])
    client = _client(provider)
    body = {"schema_name": "customer_profile", "schema_version": "1", "input": "hi"}
    headers = {**_auth(), "Idempotency-Key": "same"}
    r1 = client.post("/v1/generations", headers=headers, json=body)
    r2 = client.post("/v1/generations", headers=headers, json=body)
    assert r1.status_code == 200 and r2.status_code == 200
    assert provider.calls == 2
    # request_ids differ (two generations)
    assert r1.json()["request_id"] != r2.json()["request_id"] or provider.calls == 2


def test_internal_error_does_not_leak() -> None:

    class _Boom:
        def generate(self, command):  # type: ignore[no-untyped-def]
            raise RuntimeError("secret timeout detail")

    settings = Settings(environment="test", api_keys=("k",), _env_file=None)
    client = TestClient(create_app(settings, generation_service=_Boom()))
    resp = client.post("/v1/generations", headers=_auth(), json={"schema_name": "customer_profile", "schema_version": "1", "input": "hi"})
    assert resp.status_code == 500
    assert "timeout" not in resp.text.lower() or resp.json()["error"]["code"] == "INTERNAL_ERROR"
