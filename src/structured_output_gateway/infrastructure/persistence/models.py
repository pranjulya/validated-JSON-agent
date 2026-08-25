from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class GenerationRequestRow(Base):
    __tablename__ = "generation_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    request_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    client_id: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_name: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_alias: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default"
    )
    model_alias: Mapped[str] = mapped_column(String(64), nullable=False, server_default="default")
    input_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    terminal_failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    logical_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    provider_call_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    validation_retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    provider_retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    input_tokens_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('RECEIVED','SUCCEEDED','FAILED','REJECTED')",
            name="ck_generation_requests_status",
        ),
        Index("ix_generation_requests_client_id", "client_id"),
        Index("ix_generation_requests_created_at", "created_at"),
    )

    attempts: Mapped[list[GenerationAttemptRow]] = relationship(
        "GenerationAttemptRow", back_populates="generation_request", cascade="all, delete-orphan"
    )


class GenerationAttemptRow(Base):
    __tablename__ = "generation_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    generation_request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("generation_requests.id", ondelete="CASCADE"), nullable=False
    )
    logical_attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_call_number: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_kind: Mapped[str] = mapped_column(String(32), nullable=False, server_default="INITIAL")
    provider_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retry_disposition: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="NONE"
    )
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "attempt_kind IN ('INITIAL','VALIDATION_REPAIR','PROVIDER_RETRY')",
            name="ck_generation_attempts_kind",
        ),
        CheckConstraint(
            "retry_disposition IN ('NONE','PROVIDER_RETRY','VALIDATION_REPAIR','STOP')",
            name="ck_generation_attempts_disposition",
        ),
        Index("ix_generation_attempts_request_id", "generation_request_id"),
        UniqueConstraint(
            "generation_request_id",
            "provider_call_number",
            name="uq_generation_attempts_call_number",
        ),
    )

    generation_request: Mapped[GenerationRequestRow] = relationship(
        "GenerationRequestRow", back_populates="attempts"
    )
    validation_failures: Mapped[list[ValidationFailureRow]] = relationship(
        "ValidationFailureRow", back_populates="generation_attempt", cascade="all, delete-orphan"
    )


class ValidationFailureRow(Base):
    __tablename__ = "validation_failures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    generation_attempt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("generation_attempts.id", ondelete="CASCADE"), nullable=False
    )
    layer: Mapped[str] = mapped_column(String(32), nullable=False)
    issue_code: Mapped[str] = mapped_column(String(128), nullable=False)
    field_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    safe_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    repairable: Mapped[bool] = mapped_column(nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "layer IN ('PARSE','SCHEMA','BUSINESS')", name="ck_validation_failures_layer"
        ),
        Index("ix_validation_failures_attempt_id", "generation_attempt_id"),
        Index("ix_validation_failures_issue_code", "issue_code"),
    )

    generation_attempt: Mapped[GenerationAttemptRow] = relationship(
        "GenerationAttemptRow", back_populates="validation_failures"
    )
