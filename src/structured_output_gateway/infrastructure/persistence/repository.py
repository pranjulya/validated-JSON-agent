"""Repository implementations for audit metadata persistence."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import (
    GenerationCommand,
    GenerationMetadata,
    RequestStatus,
    UsageMetrics,
)
from structured_output_gateway.infrastructure.persistence.models import (
    GenerationAttemptModel,
    GenerationRequestModel,
    IdempotencyRecordModel,
    ValidationFailureModel,
)
from structured_output_gateway.ports.repository import (
    AttemptRecord,
    GenerationRepositoryPort,
    IdempotencyRecord,
)


class InMemoryGenerationRepository(GenerationRepositoryPort):
    """Thread-safe in-memory repository for tests, local execution, and development."""

    def __init__(self) -> None:
        self.requests: dict[str, dict[str, Any]] = {}
        self.attempts: list[AttemptRecord] = []
        self.idempotency_store: dict[str, IdempotencyRecord] = {}

    def backend_name(self) -> str:
        return "in_memory"

    async def record_request_received(
        self,
        command: GenerationCommand,
        input_fingerprint: str,
    ) -> None:
        self.requests[command.request_id] = {
            "request_id": command.request_id,
            "client_id": command.client_id,
            "schema_name": command.schema_name,
            "schema_version": command.schema_version,
            "provider_alias": command.provider_alias,
            "model_alias": command.model_alias,
            "input_fingerprint": input_fingerprint,
            "status": RequestStatus.RECEIVED.value,
            "created_at": datetime.now(UTC),
        }

    async def record_attempt(self, attempt: AttemptRecord) -> None:
        self.attempts.append(attempt)

    async def complete_success(
        self,
        request_id: str,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        if request_id in self.requests:
            req = self.requests[request_id]
            req["status"] = RequestStatus.SUCCEEDED.value
            req["logical_attempts"] = metadata.logical_attempts
            req["provider_calls"] = metadata.provider_calls
            req["validation_retries"] = metadata.validation_retries
            req["provider_retries"] = metadata.provider_retries
            req["input_tokens"] = usage.input_tokens
            req["output_tokens"] = usage.output_tokens
            req["latency_ms"] = usage.latency_ms
            req["completed_at"] = datetime.now(UTC)

    async def complete_failure(
        self,
        request_id: str,
        terminal_failure_code: FailureCode,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        if request_id in self.requests:
            req = self.requests[request_id]
            req["status"] = RequestStatus.FAILED.value
            req["terminal_failure_code"] = terminal_failure_code.value
            req["logical_attempts"] = metadata.logical_attempts
            req["provider_calls"] = metadata.provider_calls
            req["validation_retries"] = metadata.validation_retries
            req["provider_retries"] = metadata.provider_retries
            req["input_tokens"] = usage.input_tokens
            req["output_tokens"] = usage.output_tokens
            req["latency_ms"] = usage.latency_ms
            req["completed_at"] = datetime.now(UTC)

    async def get_idempotency_record(
        self,
        client_id: str,
        idempotency_key_hash: str,
    ) -> IdempotencyRecord | None:
        key = f"{client_id}:{idempotency_key_hash}"
        record = self.idempotency_store.get(key)
        if record and record.expires_at > datetime.now(UTC):
            return record
        return None

    async def save_idempotency_record(self, record: IdempotencyRecord) -> None:
        key = f"{record.client_id}:{record.idempotency_key_hash}"
        self.idempotency_store[key] = record


class SQLAlchemyGenerationRepository(GenerationRepositoryPort):
    """Production database repository using SQLAlchemy async sessions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def backend_name(self) -> str:
        return "sqlalchemy"

    async def record_request_received(
        self,
        command: GenerationCommand,
        input_fingerprint: str,
    ) -> None:
        model = GenerationRequestModel(
            request_id=command.request_id,
            client_id=command.client_id,
            schema_name=command.schema_name,
            schema_version=command.schema_version,
            provider_alias=command.provider_alias,
            model_alias=command.model_alias,
            input_fingerprint=input_fingerprint,
            status="RECEIVED",
        )
        self._session.add(model)
        await self._session.commit()

    async def record_attempt(self, attempt: AttemptRecord) -> None:
        model = GenerationAttemptModel(
            request_id=attempt.request_id,
            logical_attempt_number=attempt.logical_attempt_number,
            provider_call_number=attempt.provider_call_number,
            attempt_kind=attempt.attempt_kind.value,
            provider_request_id=attempt.provider_request_id,
            finish_reason=attempt.finish_reason,
            failure_code=attempt.failure_code.value if attempt.failure_code else None,
            retry_disposition=attempt.retry_disposition.value,
            input_tokens=attempt.usage.input_tokens,
            output_tokens=attempt.usage.output_tokens,
            latency_ms=int(attempt.usage.latency_ms),
            started_at=attempt.started_at,
            completed_at=attempt.completed_at,
        )
        self._session.add(model)
        await self._session.flush()

        for issue in attempt.issues:
            failure_row = ValidationFailureModel(
                attempt_id=model.id,
                layer=issue.layer,
                issue_code=issue.code,
                field_path=issue.path,
                safe_message=issue.message,
                repairable=issue.repairable,
            )
            self._session.add(failure_row)

        await self._session.commit()

    async def complete_success(
        self,
        request_id: str,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        stmt = (
            update(GenerationRequestModel)
            .where(GenerationRequestModel.request_id == request_id)
            .values(
                status="SUCCEEDED",
                logical_attempt_count=metadata.logical_attempts,
                provider_call_count=metadata.provider_calls,
                validation_retry_count=metadata.validation_retries,
                provider_retry_count=metadata.provider_retries,
                input_tokens_total=usage.input_tokens,
                output_tokens_total=usage.output_tokens,
                latency_ms=int(usage.latency_ms),
                completed_at=datetime.utcnow(),
            )
        )
        await self._session.execute(stmt)
        await self._session.commit()

    async def complete_failure(
        self,
        request_id: str,
        terminal_failure_code: FailureCode,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        stmt = (
            update(GenerationRequestModel)
            .where(GenerationRequestModel.request_id == request_id)
            .values(
                status="FAILED",
                terminal_failure_code=terminal_failure_code.value,
                logical_attempt_count=metadata.logical_attempts,
                provider_call_count=metadata.provider_calls,
                validation_retry_count=metadata.validation_retries,
                provider_retry_count=metadata.provider_retries,
                input_tokens_total=usage.input_tokens,
                output_tokens_total=usage.output_tokens,
                latency_ms=int(usage.latency_ms),
                completed_at=datetime.utcnow(),
            )
        )
        await self._session.execute(stmt)
        await self._session.commit()

    async def get_idempotency_record(
        self,
        client_id: str,
        idempotency_key_hash: str,
    ) -> IdempotencyRecord | None:
        stmt = select(IdempotencyRecordModel).where(
            IdempotencyRecordModel.client_id == client_id,
            IdempotencyRecordModel.idempotency_key_hash == idempotency_key_hash,
            IdempotencyRecordModel.expires_at > datetime.utcnow(),
        )
        result = await self._session.execute(stmt)
        row = result.scalars().first()
        if not row:
            return None
        return IdempotencyRecord(
            client_id=row.client_id,
            idempotency_key_hash=row.idempotency_key_hash,
            request_hash=row.request_hash,
            status=row.status,
            encrypted_response=row.encrypted_response,
            expires_at=row.expires_at,
        )

    async def save_idempotency_record(self, record: IdempotencyRecord) -> None:
        model = IdempotencyRecordModel(
            client_id=record.client_id,
            idempotency_key_hash=record.idempotency_key_hash,
            request_hash=record.request_hash,
            status=record.status,
            encrypted_response=record.encrypted_response,
            expires_at=record.expires_at,
        )
        self._session.add(model)
        await self._session.commit()
