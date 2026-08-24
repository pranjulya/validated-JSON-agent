"""Initial audit tables.

Revision ID: 0001_initial
Revises: 
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generation_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("schema_name", sa.String(length=128), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("provider_alias", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column("model_alias", sa.String(length=64), nullable=False, server_default="default"),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("terminal_failure_code", sa.String(length=64), nullable=True),
        sa.Column("logical_attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("provider_call_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("validation_retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("provider_retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("input_tokens_total", sa.Integer(), nullable=True),
        sa.Column("output_tokens_total", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('RECEIVED','SUCCEEDED','FAILED','REJECTED')", name="ck_generation_requests_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id"),
    )
    op.create_index("ix_generation_requests_client_id", "generation_requests", ["client_id"])
    op.create_index("ix_generation_requests_created_at", "generation_requests", ["created_at"])

    op.create_table(
        "generation_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("generation_request_id", sa.String(length=36), nullable=False),
        sa.Column("logical_attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider_call_number", sa.Integer(), nullable=False),
        sa.Column("attempt_kind", sa.String(length=32), server_default="INITIAL", nullable=False),
        sa.Column("provider_request_id", sa.String(length=128), nullable=True),
        sa.Column("finish_reason", sa.String(length=64), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("retry_disposition", sa.String(length=32), server_default="NONE", nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempt_kind IN ('INITIAL','VALIDATION_REPAIR','PROVIDER_RETRY')", name="ck_generation_attempts_kind"),
        sa.CheckConstraint("retry_disposition IN ('NONE','PROVIDER_RETRY','VALIDATION_REPAIR','STOP')", name="ck_generation_attempts_disposition"),
        sa.ForeignKeyConstraint(["generation_request_id"], ["generation_requests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("generation_request_id", "provider_call_number", name="uq_generation_attempts_call_number"),
    )
    op.create_index("ix_generation_attempts_request_id", "generation_attempts", ["generation_request_id"])

    op.create_table(
        "validation_failures",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("generation_attempt_id", sa.String(length=36), nullable=False),
        sa.Column("layer", sa.String(length=32), nullable=False),
        sa.Column("issue_code", sa.String(length=128), nullable=False),
        sa.Column("field_path", sa.Text(), nullable=True),
        sa.Column("safe_message", sa.Text(), nullable=True),
        sa.Column("repairable", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("layer IN ('PARSE','SCHEMA','BUSINESS')", name="ck_validation_failures_layer"),
        sa.ForeignKeyConstraint(["generation_attempt_id"], ["generation_attempts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_validation_failures_attempt_id", "validation_failures", ["generation_attempt_id"])
    op.create_index("ix_validation_failures_issue_code", "validation_failures", ["issue_code"])


def downgrade() -> None:
    op.drop_table("validation_failures")
    op.drop_table("generation_attempts")
    op.drop_table("generation_requests")
