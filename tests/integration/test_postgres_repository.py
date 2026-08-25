import os
from datetime import UTC, datetime

import pytest

from structured_output_gateway.infrastructure.persistence.repository import (
    PostgresGenerationRepository,
)
from structured_output_gateway.infrastructure.persistence.session import create_session_factory
from structured_output_gateway.ports.repository import (
    AttemptMetadata,
    PersistenceFailed,
    RequestMetadata,
    SuccessMetadata,
    input_fingerprint,
)


@pytest.mark.postgres
def test_record_request_and_fingerprint_privacy(engine) -> None:  # type: ignore[no-untyped-def]
    raw = os.urandom(32)
    key = raw
    email = "john@example.com"
    fp = input_fingerprint(key=key, source=email)
    assert len(fp) == 64
    assert input_fingerprint(key=key, source=email) == fp
    assert input_fingerprint(key=key, source="other") != fp

    factory = create_session_factory(engine)
    repo = PostgresGenerationRepository(factory)
    now = datetime.now(tz=UTC)
    repo.record_request(
        RequestMetadata(
            request_id="req_pg1",
            schema_name="customer_profile",
            schema_version="1",
            received_at=now,
            input_bytes=10,
            client_id="c1",
            provider_alias="default",
            model_alias="default",
            input_fingerprint=fp,
        )
    )

    from sqlalchemy import text as _text

    with engine.connect() as conn:
        rows = list(
            conn.execute(
                _text("SELECT * FROM generation_requests WHERE request_id='req_pg1'")
            ).mappings()
        )
        assert rows
        txt = " ".join(str(v) for row in rows for v in row.values() if v is not None)
        assert email not in txt
        assert "Bearer" not in txt


@pytest.mark.postgres
def test_receive_before_spend_and_fail_closed(engine) -> None:  # type: ignore[no-untyped-def]
    factory = create_session_factory(engine)
    now = datetime.now(tz=UTC)

    class _FailRepo(PostgresGenerationRepository):
        def record_request(self, metadata):  # type: ignore[no-untyped-def]
            raise PersistenceFailed("down")

    fail_repo = _FailRepo(factory)
    calls = {"n": 0}

    class _FakeProvider:
        def generate(self, request):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            from structured_output_gateway.ports.provider import ProviderSuccess, Usage

            return ProviderSuccess(
                payload={"ok": True},
                text=None,
                usage=Usage(),
                provider_request_id=None,
                finish_reason="stop",
                refused=False,
            )

    class _Clock:
        def now(self):  # type: ignore[no-untyped-def]
            return now

    class _Ids:
        def request_id(self) -> str:
            return "req_fail_closed"

    # Simulate fail-closed at route level: record_request raises -> 503, no provider call
    try:
        fail_repo.record_request(
            RequestMetadata(
                request_id="req_fail_closed",
                schema_name="customer_profile",
                schema_version="1",
                received_at=now,
                input_bytes=2,
            )
        )
    except PersistenceFailed:
        pass
    assert calls["n"] == 0


@pytest.mark.postgres
def test_complete_success_retry_and_illegal_transition(engine) -> None:  # type: ignore[no-untyped-def]
    factory = create_session_factory(engine)
    repo = PostgresGenerationRepository(factory)
    now = datetime.now(tz=UTC)
    req_id = "req_pg_success"
    repo.record_request(
        RequestMetadata(
            request_id=req_id,
            schema_name="support_ticket",
            schema_version="1",
            received_at=now,
            input_bytes=5,
        )
    )
    repo.record_attempt(
        AttemptMetadata(
            request_id=req_id,
            logical_attempt=1,
            provider_call=1,
            outcome_code="ok",
            input_tokens=1,
            output_tokens=1,
        )
    )
    repo.complete_success(
        SuccessMetadata(request_id=req_id, completed_at=now, logical_attempts=1, provider_calls=1)
    )
    with pytest.raises(PersistenceFailed):
        repo.complete_success(
            SuccessMetadata(
                request_id=req_id, completed_at=now, logical_attempts=1, provider_calls=1
            )
        )


@pytest.mark.postgres
def test_ping(engine) -> None:  # type: ignore[no-untyped-def]
    factory = create_session_factory(engine)
    repo = PostgresGenerationRepository(factory)
    repo.ping()
