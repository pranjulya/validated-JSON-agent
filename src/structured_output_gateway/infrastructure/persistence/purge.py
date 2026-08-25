from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete

from structured_output_gateway.infrastructure.persistence.models import (
    GenerationAttemptRow,
    GenerationRequestRow,
    ValidationFailureRow,
)


def purge_expired(  # type: ignore[no-untyped-def]
    session,
    *,
    now: datetime,
    request_retention_days: int = 30,
    attempt_retention_days: int = 30,
) -> tuple[int, int, int]:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    request_cutoff = now - timedelta(days=request_retention_days)
    attempt_cutoff = now - timedelta(days=attempt_retention_days)
    in_flight_cutoff = now - timedelta(hours=24)

    attempt_ids_subq = (
        session.query(GenerationAttemptRow.id)
        .filter(GenerationAttemptRow.started_at != None)  # noqa: E711
        .filter(GenerationAttemptRow.started_at < attempt_cutoff)
        .subquery()
    )

    validation_deleted = session.execute(
        delete(ValidationFailureRow).where(
            ValidationFailureRow.generation_attempt_id.in_(attempt_ids_subq)
        )
    ).rowcount

    attempts_deleted = session.execute(
        delete(GenerationAttemptRow).where(GenerationAttemptRow.id.in_(attempt_ids_subq))
    ).rowcount

    requests_deleted = session.execute(
        delete(GenerationRequestRow).where(
            GenerationRequestRow.status.in_(["SUCCEEDED", "FAILED", "REJECTED"]),
            GenerationRequestRow.completed_at != None,  # noqa: E711
            GenerationRequestRow.completed_at < request_cutoff,
        )
    ).rowcount

    _ = in_flight_cutoff
    session.flush()
    return (requests_deleted, attempts_deleted, validation_deleted)
