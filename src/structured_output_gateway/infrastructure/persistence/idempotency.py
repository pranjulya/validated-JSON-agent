from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from structured_output_gateway.infrastructure.persistence.crypto import open_seal, seal
from structured_output_gateway.infrastructure.persistence.models import Base
from structured_output_gateway.ports.repository import PersistenceFailed


class IdempotencyRecordRow(Base):
    __tablename__ = "idempotency_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    generation_request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    encrypted_response: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "state IN ('IN_PROGRESS','COMPLETED','FAILED')", name="ck_idempotency_records_state"
        ),
        UniqueConstraint(
            "client_id",
            "endpoint",
            "idempotency_key_hash",
            name="uq_idempotency_records_client_endpoint_key",
        ),
        Index("ix_idempotency_records_expires_at", "expires_at"),
    )


ENDPOINT = "POST /v1/generations"


def _utcnow() -> datetime:
    return datetime.now(tz=UTC)


class IdempotencyStore:
    def __init__(self, session_factory: sessionmaker[Session], encryption_key: bytes) -> None:
        self._session_factory = session_factory
        self._key = encryption_key


def acquire_or_replay(  # type: ignore[no-untyped-def]
    session_factory,
    encryption_key: bytes,
    *,
    client_id: str,
    idempotency_key: str,
    request_hash: str,
    generation_request_id: str,
    ttl_seconds: int = 86400,
    deadline: datetime | None = None,
    poll_interval_ms: int = 50,
) -> dict[str, Any] | None:
    from structured_output_gateway.infrastructure.persistence.crypto import idempotency_key_hash

    key_hash = idempotency_key_hash(idempotency_key)
    now = _utcnow()
    expires_at = now + timedelta(seconds=ttl_seconds)

    # Try to insert IN_PROGRESS
    try:
        with session_factory() as session:
            # Check existing
            existing = session.execute(
                select(IdempotencyRecordRow).where(
                    IdempotencyRecordRow.client_id == client_id,
                    IdempotencyRecordRow.endpoint == ENDPOINT,
                    IdempotencyRecordRow.idempotency_key_hash == key_hash,
                )
            ).scalar_one_or_none()
            if existing is not None:
                if str(existing.request_hash) != request_hash:
                    return {"conflict": True, "existing": existing}
                state = str(existing.state)
                if state == "IN_PROGRESS":
                    # Coalesce: wait
                    while True:
                        if deadline is not None and _utcnow() >= deadline:
                            return {"deadline_exceeded": True}
                        session.refresh(existing)
                        state2 = str(existing.state)
                        if state2 in ("COMPLETED", "FAILED"):
                            blob = existing.encrypted_response
                            if blob is None:
                                return None  # TTL-deleted: generate anew; caller deletes row
                            try:
                                plaintext = open_seal(
                                    encryption_key,
                                    client_id=client_id,
                                    request_hash=request_hash,
                                    blob=bytes(blob),
                                )
                            except Exception as exc:
                                raise PersistenceFailed(str(exc)) from exc
                            body = json.loads(plaintext.decode("utf-8"))
                            return {
                                "replay": True,
                                "http_status": int(existing.http_status or 200),
                                "body": body,
                            }
                        time.sleep(poll_interval_ms / 1000.0)
                if state in ("COMPLETED", "FAILED"):
                    # Check TTL
                    if existing.expires_at is not None and now >= (
                        existing.expires_at.replace(tzinfo=UTC)
                        if existing.expires_at.tzinfo is None
                        else existing.expires_at
                    ):
                        # Expired: delete row so reuse is allowed
                        session.delete(existing)
                        session.commit()
                        # Fall through to insert new
                    else:
                        blob = existing.encrypted_response
                        if blob is None:
                            session.delete(existing)
                            session.commit()
                        else:
                            try:
                                plaintext = open_seal(
                                    encryption_key,
                                    client_id=client_id,
                                    request_hash=request_hash,
                                    blob=bytes(blob),
                                )
                            except Exception as exc:
                                raise PersistenceFailed(str(exc)) from exc
                            body = json.loads(plaintext.decode("utf-8"))
                            return {
                                "replay": True,
                                "http_status": int(existing.http_status or 200),
                                "body": body,
                            }
                            # persisted replay handled above; fall through only if expired
                # If we deleted, fall through to insert
                if (
                    session.execute(
                        select(IdempotencyRecordRow).where(
                            IdempotencyRecordRow.client_id == client_id,
                            IdempotencyRecordRow.endpoint == ENDPOINT,
                            IdempotencyRecordRow.idempotency_key_hash == key_hash,
                        )
                    ).scalar_one_or_none()
                    is not None
                ):
                    # Another path already handled
                    return {"replay": True, "http_status": 200, "body": {}}  # unreachable but typed

            row = IdempotencyRecordRow(
                id=str(uuid.uuid4()),
                client_id=client_id,
                endpoint=ENDPOINT,
                idempotency_key_hash=key_hash,
                request_hash=request_hash,
                state="IN_PROGRESS",
                generation_request_id=generation_request_id,
                encrypted_response=None,
                http_status=None,
                expires_at=expires_at,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.commit()
            return None  # caller should generate
    except IntegrityError:
        # Concurrent winner: re-read and wait/replay
        with session_factory() as session:
            existing = session.execute(
                select(IdempotencyRecordRow).where(
                    IdempotencyRecordRow.client_id == client_id,
                    IdempotencyRecordRow.endpoint == ENDPOINT,
                    IdempotencyRecordRow.idempotency_key_hash == key_hash,
                )
            ).scalar_one_or_none()
            if existing is None:
                return None
            if str(existing.request_hash) != request_hash:
                return {"conflict": True, "existing": existing}
            state = str(existing.state)
            if state in ("COMPLETED", "FAILED"):
                blob = existing.encrypted_response
                if blob is not None:
                    try:
                        plaintext = open_seal(
                            encryption_key,
                            client_id=client_id,
                            request_hash=request_hash,
                            blob=bytes(blob),
                        )
                    except Exception as exc:
                        raise PersistenceFailed(str(exc)) from exc
                    body = json.loads(plaintext.decode("utf-8"))
                    return {
                        "replay": True,
                        "http_status": int(existing.http_status or 200),
                        "body": body,
                    }
                return None
            # IN_PROGRESS: coalesce by waiting
            while True:
                if deadline is not None and _utcnow() >= deadline:
                    return {"deadline_exceeded": True}
                session.refresh(existing)
                state2 = str(existing.state)
                if state2 in ("COMPLETED", "FAILED"):
                    blob = existing.encrypted_response
                    if blob is None:
                        return None
                    try:
                        plaintext = open_seal(
                            encryption_key,
                            client_id=client_id,
                            request_hash=request_hash,
                            blob=bytes(blob),
                        )
                    except Exception as exc:
                        raise PersistenceFailed(str(exc)) from exc
                    body = json.loads(plaintext.decode("utf-8"))
                    return {
                        "replay": True,
                        "http_status": int(existing.http_status or 200),
                        "body": body,
                    }
                time.sleep(poll_interval_ms / 1000.0)
    return None


def complete_idempotency(  # type: ignore[no-untyped-def]
    session_factory,
    encryption_key: bytes,
    *,
    client_id: str,
    idempotency_key: str,
    request_hash: str,
    http_status: int,
    response_body: dict[str, object],
) -> None:
    from structured_output_gateway.infrastructure.persistence.crypto import idempotency_key_hash

    key_hash = idempotency_key_hash(idempotency_key)
    plaintext = json.dumps(
        response_body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    blob = seal(encryption_key, client_id=client_id, request_hash=request_hash, plaintext=plaintext)
    state = "COMPLETED" if 200 <= http_status < 300 else "FAILED"
    with session_factory() as session:
        row = session.execute(
            select(IdempotencyRecordRow).where(
                IdempotencyRecordRow.client_id == client_id,
                IdempotencyRecordRow.endpoint == ENDPOINT,
                IdempotencyRecordRow.idempotency_key_hash == key_hash,
            )
        ).scalar_one_or_none()
        if row is None:
            return
        row.state = state
        row.http_status = http_status
        row.encrypted_response = blob
        row.updated_at = _utcnow()
        session.commit()


def purge_expired_idempotency(session, *, now: datetime) -> int:  # type: ignore[no-untyped-def]
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    from sqlalchemy import delete

    result = session.execute(
        delete(IdempotencyRecordRow).where(IdempotencyRecordRow.expires_at <= now)
    )
    session.flush()
    return int(result.rowcount or 0)
