from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from structured_output_gateway.infrastructure.persistence.models import (
    GenerationAttemptRow,
    GenerationRequestRow,
    ValidationFailureRow,
)
from structured_output_gateway.ports.repository import (
    AttemptMetadata,
    FailureMetadata,
    PersistenceFailed,
    RequestMetadata,
    SuccessMetadata,
    ValidationIssueRecord,
)

_VALID_REQUEST_STATUSES = {"RECEIVED", "SUCCEEDED", "FAILED", "REJECTED"}
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "RECEIVED": {"SUCCEEDED", "FAILED", "REJECTED"},
}


def _utcnow() -> datetime:
    return datetime.now(tz=UTC)


class PostgresGenerationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record_request(self, metadata: RequestMetadata) -> None:
        try:
            with self._session_factory() as session:
                row = GenerationRequestRow(
                    id=str(uuid.uuid4()),
                    request_id=metadata.request_id,
                    client_id=metadata.client_id,
                    schema_name=metadata.schema_name,
                    schema_version=metadata.schema_version,
                    provider_alias=metadata.provider_alias,
                    model_alias=metadata.model_alias,
                    input_fingerprint=metadata.input_fingerprint,
                    status="RECEIVED",
                    terminal_failure_code=None,
                    logical_attempt_count=0,
                    provider_call_count=0,
                    validation_retry_count=0,
                    provider_retry_count=0,
                    input_tokens_total=None,
                    output_tokens_total=None,
                    latency_ms=None,
                    created_at=metadata.received_at,
                    completed_at=None,
                )
                session.add(row)
                session.commit()
        except (IntegrityError, OperationalError) as exc:
            raise PersistenceFailed(str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            raise PersistenceFailed(str(exc)) from exc

    def record_attempt(self, metadata: AttemptMetadata) -> None:
        try:
            with self._session_factory() as session:
                req_row = session.execute(
                    select(GenerationRequestRow).where(
                        GenerationRequestRow.request_id == metadata.request_id
                    )
                ).scalar_one_or_none()
                if req_row is None:
                    raise PersistenceFailed(f"request {metadata.request_id!r} not found")
                started = metadata.started_at or _utcnow()
                completed = metadata.completed_at or _utcnow()
                row = GenerationAttemptRow(
                    id=str(uuid.uuid4()),
                    generation_request_id=str(req_row.id),
                    logical_attempt_number=metadata.logical_attempt,
                    provider_call_number=metadata.provider_call,
                    attempt_kind=metadata.attempt_kind.value
                    if metadata.attempt_kind
                    else "INITIAL",
                    provider_request_id=metadata.provider_request_id,
                    finish_reason=metadata.finish_reason,
                    failure_code=metadata.failure_code,
                    retry_disposition=metadata.retry_disposition.value
                    if metadata.retry_disposition
                    else "NONE",
                    input_tokens=metadata.input_tokens,
                    output_tokens=metadata.output_tokens,
                    latency_ms=metadata.latency_ms,
                    started_at=started,
                    completed_at=completed,
                )
                session.add(row)
                session.commit()
        except PersistenceFailed:
            raise
        except (IntegrityError, OperationalError) as exc:
            raise PersistenceFailed(str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            raise PersistenceFailed(str(exc)) from exc

    def record_validation_issues(self, issues: tuple[ValidationIssueRecord, ...]) -> None:
        if not issues:
            return
        try:
            with self._session_factory() as session:
                for issue in issues:
                    row = ValidationFailureRow(
                        id=str(uuid.uuid4()),
                        generation_attempt_id=issue.generation_attempt_id or str(uuid.uuid4()),
                        layer=issue.layer.value
                        if hasattr(issue.layer, "value")
                        else str(issue.layer),
                        issue_code=issue.issue_code,
                        field_path=issue.field_path,
                        safe_message=(issue.safe_message or "")[:256]
                        if issue.safe_message
                        else None,
                        repairable=issue.repairable,
                        created_at=_utcnow(),
                    )
                    if issue.generation_attempt_id is None:
                        raise PersistenceFailed(
                            "generation_attempt_id is required for validation issues"
                        )
                    exists = session.execute(
                        select(GenerationAttemptRow.id).where(
                            GenerationAttemptRow.id == issue.generation_attempt_id
                        )
                    ).scalar_one_or_none()
                    if exists is None:
                        raise PersistenceFailed(
                            f"attempt {issue.generation_attempt_id!r} not found"
                        )
                    session.add(row)
                session.commit()
        except PersistenceFailed:
            raise
        except (IntegrityError, OperationalError) as exc:
            raise PersistenceFailed(str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            raise PersistenceFailed(str(exc)) from exc

    def complete_success(self, metadata: SuccessMetadata) -> None:
        self._complete(metadata.request_id, "SUCCEEDED", metadata.completed_at, metadata)

    def complete_failure(self, metadata: FailureMetadata) -> None:
        self._complete(metadata.request_id, "FAILED", metadata.completed_at, metadata)

    def _complete(
        self, request_id: str, target: str, completed_at: datetime, metadata: object
    ) -> None:
        try:
            with self._session_factory() as session:
                row = session.execute(
                    select(GenerationRequestRow).where(
                        GenerationRequestRow.request_id == request_id
                    )
                ).scalar_one_or_none()
                if row is None:
                    raise PersistenceFailed(f"request {request_id!r} not found")
                current = str(row.status)
                if current not in _VALID_REQUEST_STATUSES:
                    raise PersistenceFailed(f"invalid status {current!r}")
                allowed = _ALLOWED_TRANSITIONS.get(current, set())
                if target not in allowed:
                    raise PersistenceFailed(f"illegal transition {current!r} -> {target!r}")
                row.status = target
                row.completed_at = completed_at
                failure_code = getattr(metadata, "code", None)
                if failure_code is not None:
                    row.terminal_failure_code = (
                        failure_code.value if hasattr(failure_code, "value") else str(failure_code)
                    )
                row.logical_attempt_count = getattr(metadata, "logical_attempts", 0)
                row.provider_call_count = getattr(metadata, "provider_calls", 0)
                if hasattr(metadata, "input_tokens_total"):
                    row.input_tokens_total = metadata.input_tokens_total
                if hasattr(metadata, "output_tokens_total"):
                    row.output_tokens_total = metadata.output_tokens_total
                if hasattr(metadata, "latency_ms"):
                    row.latency_ms = metadata.latency_ms
                session.commit()
        except PersistenceFailed:
            raise
        except (IntegrityError, OperationalError) as exc:
            raise PersistenceFailed(str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            raise PersistenceFailed(str(exc)) from exc

    def ping(self) -> None:
        try:
            with self._session_factory() as session:
                session.execute(text("SELECT 1"))
        except (OperationalError, IntegrityError) as exc:
            raise PersistenceFailed(str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            raise PersistenceFailed(str(exc)) from exc
