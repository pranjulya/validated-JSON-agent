from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from structured_output_gateway.domain.failures import FailureCode


@dataclass(frozen=True, slots=True)
class RequestMetadata:
    request_id: str
    schema_name: str
    schema_version: str
    received_at: datetime
    input_bytes: int


@dataclass(frozen=True, slots=True)
class AttemptMetadata:
    request_id: str
    logical_attempt: int
    provider_call: int
    outcome_code: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class SuccessMetadata:
    request_id: str
    completed_at: datetime
    logical_attempts: int
    provider_calls: int


@dataclass(frozen=True, slots=True)
class FailureMetadata:
    request_id: str
    completed_at: datetime
    code: FailureCode
    cause_code: FailureCode | None
    logical_attempts: int
    provider_calls: int


@runtime_checkable
class GenerationRepository(Protocol):
    def record_request(self, metadata: RequestMetadata) -> None:
        """Persist receipt metadata; raise ``PersistenceFailed`` on hard failure."""
        ...

    def record_attempt(self, metadata: AttemptMetadata) -> None:
        """Persist attempt metadata; raise ``PersistenceFailed`` on hard failure."""
        ...

    def complete_success(self, metadata: SuccessMetadata) -> None:
        """Persist successful completion; raise ``PersistenceFailed`` on hard failure."""
        ...

    def complete_failure(self, metadata: FailureMetadata) -> None:
        """Persist failed completion; raise ``PersistenceFailed`` on hard failure."""
        ...
