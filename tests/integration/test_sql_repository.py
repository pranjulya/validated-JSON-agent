"""SQLAlchemy audit repository against a real (SQLite) database."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import (
    AttemptKind,
    GenerationCommand,
    GenerationMetadata,
    UsageMetrics,
    ValidationIssue,
)
from structured_output_gateway.infrastructure.persistence.repository import (
    SQLAlchemyGenerationRepository,
)
from structured_output_gateway.ports.repository import AttemptRecord, IdempotencyRecord


@pytest.fixture
async def repo(tmp_path: Path) -> AsyncGenerator[SQLAlchemyGenerationRepository, None]:
    repository = SQLAlchemyGenerationRepository.from_url(f"sqlite+aiosqlite:///{tmp_path}/t.db")
    await repository.initialize()
    yield repository
    await repository.dispose()


async def _scalar(repo: SQLAlchemyGenerationRepository, sql: str) -> object:
    async with repo._engine.connect() as conn:
        return (await conn.execute(text(sql))).scalar()


async def test_full_request_lifecycle_is_persisted(repo: SQLAlchemyGenerationRepository) -> None:
    command = GenerationCommand(
        schema_name="customer_profile", schema_version="1", input_text="x", request_id="req_1"
    )
    await repo.ping()
    await repo.record_request_received(command, "fingerprint")
    await repo.record_attempt(
        AttemptRecord(
            request_id="req_1",
            logical_attempt_number=1,
            provider_call_number=1,
            attempt_kind=AttemptKind.INITIAL,
            failure_code=FailureCode.SCHEMA_VALIDATION_ERROR,
            issues=[
                ValidationIssue(
                    code="X", path="name", message="bad", repairable=True, layer="SCHEMA"
                )
            ],
        )
    )
    await repo.complete_failure(
        "req_1",
        FailureCode.VALIDATION_RETRY_EXHAUSTED,
        GenerationMetadata(1, 1, 0, 0, False),
        UsageMetrics(input_tokens=1, output_tokens=2, latency_ms=3.0),
    )
    assert await _scalar(repo, "select status from generation_requests") == "FAILED"
    assert await _scalar(repo, "select count(*) from validation_failures") == 1


async def test_idempotency_roundtrip_upsert_and_expiry(
    repo: SQLAlchemyGenerationRepository,
) -> None:
    def record(response: str, expires: timedelta) -> IdempotencyRecord:
        return IdempotencyRecord("c", "h", "rh", "SUCCEEDED", response, datetime.now(UTC) + expires)

    await repo.save_idempotency_record(record("one", timedelta(hours=1)))
    await repo.save_idempotency_record(record("two", timedelta(hours=1)))
    found = await repo.get_idempotency_record("c", "h")
    assert found is not None and found.encrypted_response == "two"
    assert await _scalar(repo, "select count(*) from idempotency_records") == 1

    await repo.save_idempotency_record(record("old", timedelta(hours=-1)))
    assert await repo.get_idempotency_record("c", "h") is None
