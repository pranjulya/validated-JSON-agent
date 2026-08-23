from __future__ import annotations

from collections.abc import Mapping
from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta

import pytest

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderRequest,
    ProviderSuccess,
    Usage,
)
from structured_output_gateway.ports.repository import (
    AttemptMetadata,
    FailureMetadata,
    GenerationRepository,
    RequestMetadata,
    SuccessMetadata,
)
from structured_output_gateway.ports.telemetry import Telemetry
from structured_output_gateway.ports.time import Clock, IdFactory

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


class FakeClock:
    def now(self) -> datetime:
        return NOW


class FakeIdFactory:
    def request_id(self) -> str:
        return "req_0123456789abcdef"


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
