from __future__ import annotations

from collections.abc import Mapping
from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.domain.classifier import FailureClassifier, PersistenceFailed
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
    ResilientProvider,
    Usage,
    thaw_json_value,
)
from structured_output_gateway.ports.repository import (
    AttemptMetadata,
    FailureMetadata,
    GenerationRepository,
    RequestMetadata,
    SuccessMetadata,
)
from structured_output_gateway.ports.telemetry import Telemetry
from structured_output_gateway.ports.time import (
    CancellationToken,
    Clock,
    IdFactory,
    RandomSource,
    Sleeper,
)

NOW = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)


class FakeProvider:
    def generate(self, request: ProviderRequest) -> ProviderSuccess:
        del request
        return ProviderSuccess(
            payload={"ok": True},
            text=None,
            usage=Usage(input_tokens=10, output_tokens=5),
            provider_request_id="provider_req_1",
            finish_reason="stop",
            refused=False,
        )


class FakeRepository:
    def __init__(self) -> None:
        self.records: list[object] = []

    def record_request(self, metadata: RequestMetadata) -> None:
        self.records.append(metadata)

    def record_attempt(self, metadata: AttemptMetadata) -> None:
        self.records.append(metadata)

    def complete_success(self, metadata: SuccessMetadata) -> None:
        self.records.append(metadata)

    def complete_failure(self, metadata: FailureMetadata) -> None:
        self.records.append(metadata)


class FailingRepository(FakeRepository):
    def record_request(self, metadata: RequestMetadata) -> None:
        del metadata
        raise PersistenceFailed("database unavailable")


class FakeClock:
    def now(self) -> datetime:
        return NOW


class FakeIdFactory:
    def request_id(self) -> str:
        return "req_0123456789abcdef"


class FakeSleeper:
    def sleep(self, seconds: float) -> None:
        self.seconds = seconds


class FakeRandomSource:
    def uniform(self, minimum: float, maximum: float) -> float:
        return minimum + (maximum - minimum) / 2


class FakeResilientProvider:
    def generate(
        self,
        request: ProviderRequest,
        budget: object,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        del request, budget, cancelled
        return ResilientOutcome(
            result=ProviderError(ProviderErrorKind.timeout, retry_after_seconds=2.0),
            provider_calls=1,
            provider_retries=0,
            terminal_failure=None,
        )


def _not_cancelled() -> bool:
    return False


class FakeTelemetry:
    def __init__(self) -> None:
        self.events: list[tuple[str, Mapping[str, object]]] = []

    def emit(self, event_name: str, fields: Mapping[str, object]) -> None:
        self.events.append((event_name, fields))


def test_generation_command_is_transport_independent_and_frozen() -> None:
    command = GenerationCommand("invoice_extraction", "1", "invoice text")
    assert command.provider_alias == "default"
    assert command.model_alias == "default"
    with pytest.raises(FrozenInstanceError):
        command.schema_name = "other"  # type: ignore[misc]


def test_provider_protocol_and_normalized_success() -> None:
    provider = FakeProvider()
    assert isinstance(provider, LLMProvider)
    request = ProviderRequest(
        messages=({"role": "user", "content": "data"},),
        json_schema={"type": "object"},
        model_alias="default",
        max_output_tokens=4000,
        deadline=NOW + timedelta(seconds=60),
    )
    outcome = provider.generate(request)
    assert request.temperature == 0.0
    assert outcome.payload == {"ok": True}
    assert outcome.usage.total_tokens == 15


def test_provider_request_is_frozen() -> None:
    request = ProviderRequest(
        messages=(),
        json_schema={},
        model_alias="default",
        max_output_tokens=1,
        deadline=NOW,
    )
    with pytest.raises(FrozenInstanceError):
        request.temperature = 1.0  # type: ignore[misc]


def test_provider_error_carries_optional_retry_after_seconds() -> None:
    error = ProviderError(
        ProviderErrorKind.rate_limit,
        detail="http_429",
        retry_after_seconds=2.0,
    )
    assert error.retry_after_seconds == 2.0


def test_resilient_outcome_keeps_inner_call_metadata() -> None:
    outcome = ResilientOutcome(
        result=ProviderError(ProviderErrorKind.timeout),
        provider_calls=3,
        provider_retries=2,
        terminal_failure=None,
    )
    assert outcome.provider_calls == 3
    assert outcome.provider_retries == 2
    with pytest.raises(FrozenInstanceError):
        outcome.provider_calls = 4  # type: ignore[misc]


def test_provider_request_defensively_freezes_nested_mappings() -> None:
    message = {"role": "user", "content": "original"}
    schema: dict[str, object] = {
        "type": "object",
        "required": ["x"],
        "properties": {"x": {"type": "string"}},
    }
    request = ProviderRequest(
        messages=(message,),
        json_schema=schema,
        model_alias="default",
        max_output_tokens=10,
        deadline=NOW,
    )
    message["content"] = "mutated"
    schema["type"] = "array"
    cast(list[str], schema["required"]).append("y")
    cast(dict[str, object], cast(dict[str, object], schema["properties"])["x"])["type"] = "number"
    assert request.messages[0]["content"] == "original"
    assert request.json_schema["type"] == "object"
    assert thaw_json_value(request.json_schema["required"]) == ["x"]
    properties = cast(Mapping[str, object], request.json_schema["properties"])
    assert cast(Mapping[str, object], properties["x"])["type"] == "string"
    with pytest.raises(TypeError):
        request.json_schema["type"] = "array"  # type: ignore[index]


def test_provider_success_defensively_freezes_nested_payload() -> None:
    payload: dict[str, object] = {"result": {"items": ["a"]}}
    success = ProviderSuccess(
        payload=payload,
        text=None,
        usage=Usage(),
        provider_request_id=None,
        finish_reason="stop",
        refused=False,
    )
    cast(list[str], cast(dict[str, object], payload["result"])["items"]).append("b")
    result = cast(Mapping[str, object], success.payload["result"] if success.payload else {})
    assert thaw_json_value(result["items"]) == ["a"]
    with pytest.raises(TypeError):
        result["items"] = ()  # type: ignore[index]


def test_repository_protocol_uses_only_structured_metadata() -> None:
    repository = FakeRepository()
    assert isinstance(repository, GenerationRepository)
    request = RequestMetadata("req_1", "customer_profile", "1", NOW, 128)
    attempt = AttemptMetadata("req_1", 1, 1, "success", 10, 5)
    success = SuccessMetadata("req_1", NOW, 1, 1)
    failure = FailureMetadata("req_1", NOW, FailureCode.PROVIDER_TIMEOUT, None, 1, 2)
    repository.record_request(request)
    repository.record_attempt(attempt)
    repository.complete_success(success)
    repository.complete_failure(failure)
    assert repository.records == [request, attempt, success, failure]
    field_names = {
        field.name
        for metadata_type in (RequestMetadata, AttemptMetadata, SuccessMetadata, FailureMetadata)
        for field in fields(metadata_type)
    }
    assert "raw_input" not in field_names
    assert "raw_output" not in field_names
    assert "trusted_output" not in field_names


def test_repository_hard_failure_maps_to_persistence_error() -> None:
    repository = FailingRepository()
    assert isinstance(repository, GenerationRepository)
    metadata = RequestMetadata("req_1", "customer_profile", "1", NOW, 128)
    with pytest.raises(PersistenceFailed) as exc_info:
        repository.record_request(metadata)
    failure = FailureClassifier.classify(exc_info.value)
    assert failure.code is FailureCode.PERSISTENCE_ERROR
    assert "database unavailable" not in failure.public_message


def test_clock_id_and_telemetry_protocols_are_structural() -> None:
    clock = FakeClock()
    ids = FakeIdFactory()
    telemetry = FakeTelemetry()
    assert isinstance(clock, Clock)
    assert isinstance(ids, IdFactory)
    assert isinstance(telemetry, Telemetry)
    assert clock.now() is NOW
    assert ids.request_id().startswith("req_")
    telemetry.emit("generation.received", {"schema": "customer_profile", "version": "1"})
    assert telemetry.events == [
        ("generation.received", {"schema": "customer_profile", "version": "1"})
    ]


def test_resilience_time_and_provider_ports_are_structural() -> None:
    sleeper = FakeSleeper()
    random = FakeRandomSource()
    provider = FakeResilientProvider()
    cancelled: CancellationToken = _not_cancelled
    assert isinstance(sleeper, Sleeper)
    assert isinstance(random, RandomSource)
    assert isinstance(provider, ResilientProvider)
    sleeper.sleep(0.25)
    assert sleeper.seconds == 0.25
    assert random.uniform(0.0, 0.25) == 0.125
    assert cancelled() is False
