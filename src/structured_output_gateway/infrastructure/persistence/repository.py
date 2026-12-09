"""Repository implementations for audit metadata persistence."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import (
    GenerationCommand,
    GenerationMetadata,
    RequestStatus,
    UsageMetrics,
)
from structured_output_gateway.infrastructure.persistence.models import (
    Base,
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


def _naive_utc(value: datetime) -> datetime:
    """Columns are timezone-naive UTC; PostgreSQL rejects aware datetimes for them."""
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def _now_naive_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class InMemoryGenerationRepository(GenerationRepositoryPort):
    """Thread-safe in-memory repository for tests, local execution, and development."""

    def __init__(self) -> None:
        self.requests: dict[str, dict[str, Any]] = {}
        self.attempts: list[AttemptRecord] = []
        self.idempotency_store: dict[str, IdempotencyRecord] = {}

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
    """Durable repository (SQLite or PostgreSQL); one short-lived session per operation."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def from_url(cls, database_url: str) -> "SQLAlchemyGenerationRepository":
        return cls(create_async_engine(database_url, pool_pre_ping=True))

    async def initialize(self) -> None:
        """Create tables if they do not exist."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def ping(self) -> None:
        async with self._engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        await self._engine.dispose()

    async def record_request_received(
        self,
        command: GenerationCommand,
        input_fingerprint: str,
    ) -> None:
        async with self._sessions() as session:
            session.add(
                GenerationRequestModel(
                    request_id=command.request_id,
                    client_id=command.client_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    provider_alias=command.provider_alias,
                    model_alias=command.model_alias,
                    input_fingerprint=input_fingerprint,
                    status="RECEIVED",
                )
            )
            await session.commit()

    async def record_attempt(self, attempt: AttemptRecord) -> None:
        async with self._sessions() as session:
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
                started_at=_naive_utc(attempt.started_at),
                completed_at=_naive_utc(attempt.completed_at),
            )
            session.add(model)
            await session.flush()

            for issue in attempt.issues:
                session.add(
                    ValidationFailureModel(
                        attempt_id=model.id,
                        layer=issue.layer,
                        issue_code=issue.code,
                        field_path=issue.path,
                        safe_message=issue.message,
                        repairable=issue.repairable,
                    )
                )
            await session.commit()

    async def complete_success(
        self,
        request_id: str,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        await self._complete(request_id, "SUCCEEDED", None, metadata, usage)

    async def complete_failure(
        self,
        request_id: str,
        terminal_failure_code: FailureCode,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        await self._complete(request_id, "FAILED", terminal_failure_code.value, metadata, usage)

    async def _complete(
        self,
        request_id: str,
        status: str,
        failure_code: str | None,
        metadata: GenerationMetadata,
        usage: UsageMetrics,
    ) -> None:
        stmt = (
            update(GenerationRequestModel)
            .where(GenerationRequestModel.request_id == request_id)
            .values(
                status=status,
                terminal_failure_code=failure_code,
                logical_attempt_count=metadata.logical_attempts,
                provider_call_count=metadata.provider_calls,
                validation_retry_count=metadata.validation_retries,
                provider_retry_count=metadata.provider_retries,
                input_tokens_total=usage.input_tokens,
                output_tokens_total=usage.output_tokens,
                latency_ms=int(usage.latency_ms),
                completed_at=_now_naive_utc(),
            )
        )
        async with self._sessions() as session:
            await session.execute(stmt)
            await session.commit()

    async def get_idempotency_record(
        self,
        client_id: str,
        idempotency_key_hash: str,
    ) -> IdempotencyRecord | None:
        stmt = select(IdempotencyRecordModel).where(
            IdempotencyRecordModel.client_id == client_id,
            IdempotencyRecordModel.idempotency_key_hash == idempotency_key_hash,
            IdempotencyRecordModel.expires_at > _now_naive_utc(),
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).scalars().first()
        if not row:
            return None
        return IdempotencyRecord(
            client_id=row.client_id,
            idempotency_key_hash=row.idempotency_key_hash,
            request_hash=row.request_hash,
            status=row.status,
            encrypted_response=row.encrypted_response,
            expires_at=row.expires_at.replace(tzinfo=UTC),
        )

    async def save_idempotency_record(self, record: IdempotencyRecord) -> None:
        async with self._sessions() as session:
            await session.execute(
                delete(IdempotencyRecordModel).where(
                    IdempotencyRecordModel.client_id == record.client_id,
                    IdempotencyRecordModel.idempotency_key_hash == record.idempotency_key_hash,
                )
            )
            session.add(
                IdempotencyRecordModel(
                    client_id=record.client_id,
                    idempotency_key_hash=record.idempotency_key_hash,
                    request_hash=record.request_hash,
                    status=record.status,
                    encrypted_response=record.encrypted_response,
                    expires_at=_naive_utc(record.expires_at),
                )
            )
            await session.commit()
