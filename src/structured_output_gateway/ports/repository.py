from __future__ import annotations

import enum
import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from structured_output_gateway.domain.failures import FailureCode


class RequestStatus(enum.StrEnum):
    RECEIVED = "RECEIVED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


class AttemptKind(enum.StrEnum):
    INITIAL = "INITIAL"
    VALIDATION_REPAIR = "VALIDATION_REPAIR"
    PROVIDER_RETRY = "PROVIDER_RETRY"


class RetryDisposition(enum.StrEnum):
    NONE = "NONE"
    PROVIDER_RETRY = "PROVIDER_RETRY"
    VALIDATION_REPAIR = "VALIDATION_REPAIR"
    STOP = "STOP"


class ValidationLayer(enum.StrEnum):
    PARSE = "PARSE"
    SCHEMA = "SCHEMA"
    BUSINESS = "BUSINESS"


class PersistenceFailed(RuntimeError):
    pass


def input_fingerprint(*, key: bytes, source: str) -> str:
    return hmac.new(key, source.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass(frozen=True, slots=True)
class RequestMetadata:
    request_id: str
    schema_name: str
    schema_version: str
    received_at: datetime
    input_bytes: int
    client_id: str = "local"
    provider_alias: str = "default"
    model_alias: str = "default"
    input_fingerprint: str | None = None


@dataclass(frozen=True, slots=True)
class AttemptMetadata:
    request_id: str
    logical_attempt: int
    provider_call: int
    outcome_code: str
    input_tokens: int
    output_tokens: int
    attempt_kind: AttemptKind = AttemptKind.INITIAL
    provider_request_id: str | None = None
    finish_reason: str | None = None
    failure_code: str | None = None
    retry_disposition: RetryDisposition = RetryDisposition.NONE
    started_at: datetime | None = None
    completed_at: datetime | None = None
    latency_ms: int | None = None


@dataclass(frozen=True, slots=True)
class ValidationIssueRecord:
    generation_attempt_id: str | None = None
    layer: ValidationLayer = ValidationLayer.SCHEMA
    issue_code: str = "UNKNOWN"
    field_path: str | None = None
    safe_message: str | None = None
    repairable: bool = True


@dataclass(frozen=True, slots=True)
class SuccessMetadata:
    request_id: str
    completed_at: datetime
    logical_attempts: int
    provider_calls: int
    input_tokens_total: int | None = None
    output_tokens_total: int | None = None
    latency_ms: int | None = None


@dataclass(frozen=True, slots=True)
class FailureMetadata:
    request_id: str
    completed_at: datetime
    code: FailureCode
    cause_code: FailureCode | None
    logical_attempts: int
    provider_calls: int
    input_tokens_total: int | None = None
    output_tokens_total: int | None = None
    latency_ms: int | None = None


@runtime_checkable
class GenerationRepository(Protocol):
    def record_request(self, metadata: RequestMetadata) -> None:
        """Persist receipt metadata; raise ``PersistenceFailed`` on hard failure."""
        ...

    def record_attempt(self, metadata: AttemptMetadata) -> None:
        """Persist attempt metadata; raise ``PersistenceFailed`` on hard failure."""
        ...

    def record_validation_issues(self, issues: tuple[ValidationIssueRecord, ...]) -> None:
        """Persist sanitized validation issues; raise ``PersistenceFailed`` on hard failure."""
        ...

    def complete_success(self, metadata: SuccessMetadata) -> None:
        """Persist successful completion; raise ``PersistenceFailed`` on hard failure."""
        ...

    def complete_failure(self, metadata: FailureMetadata) -> None:
        """Persist failed completion; raise ``PersistenceFailed`` on hard failure."""
        ...

    def ping(self) -> None:
        """SELECT 1; raise ``PersistenceFailed`` on operational failure."""
        ...
