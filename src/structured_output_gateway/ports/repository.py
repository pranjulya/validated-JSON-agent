"""Port interfaces for metadata persistence and audit logging."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import (
    AttemptKind,
    GenerationCommand,
    GenerationMetadata,
    RetryDisposition,
    UsageMetrics,
    ValidationIssue,
)


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class AttemptRecord:
    """Record of a single provider attempt."""

    request_id: str
    logical_attempt_number: int
    provider_call_number: int
    attempt_kind: AttemptKind
    provider_request_id: str | None = None
    finish_reason: str | None = None
    failure_code: FailureCode | None = None
    retry_disposition: RetryDisposition = RetryDisposition.NONE
    usage: UsageMetrics = field(default_factory=UsageMetrics)
    issues: list[ValidationIssue] = field(default_factory=list)
    started_at: datetime = field(default_factory=utc_now)
    completed_at: datetime = field(default_factory=utc_now)


@dataclass
class IdempotencyRecord:
    """Record for deduplicating client generation requests."""

    client_id: str
    idempotency_key_hash: str
    request_hash: str
    status: str
    encrypted_response: str | None = None
    expires_at: datetime = field(default_factory=utc_now)


class GenerationRepositoryPort(ABC):
    """Abstract port for metadata-only persistence."""

    @abstractmethod
    def backend_name(self) -> str:
        """Name of the persistence backend in use. Not a live connectivity probe."""
        raise NotImplementedError

    @abstractmethod
    async def record_request_received(
        self,
        command: GenerationCommand,
        input_fingerprint: str,
    ) -> None:
        """Persist RECEIVED request audit row before provider calls."""
        raise NotImplementedError

    @abstractmethod
    async def record_attempt(self, attempt: AttemptRecord) -> None:
        """Persist attempt outcome and sanitized validation issues."""
        raise NotImplementedError

    @abstractmethod
    async def complete_success(
        self,
        request_id: str,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        """Persist terminal SUCCEEDED state."""
        raise NotImplementedError

    @abstractmethod
    async def complete_failure(
        self,
        request_id: str,
        terminal_failure_code: FailureCode,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        """Persist terminal FAILED state."""
        raise NotImplementedError

    @abstractmethod
    async def get_idempotency_record(
        self,
        client_id: str,
        idempotency_key_hash: str,
    ) -> IdempotencyRecord | None:
        """Fetch existing idempotency record if present and unexpired."""
        raise NotImplementedError

    @abstractmethod
    async def save_idempotency_record(
        self,
        record: IdempotencyRecord,
    ) -> None:
        """Save or update idempotency record."""
        raise NotImplementedError
