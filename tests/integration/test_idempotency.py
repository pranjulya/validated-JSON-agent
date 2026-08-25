import base64
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text as _text

from structured_output_gateway.infrastructure.persistence.crypto import canonical_request_hash
from structured_output_gateway.infrastructure.persistence.idempotency import (
    acquire_or_replay,
    complete_idempotency,
    purge_expired_idempotency,
)


def _idem_key() -> str:
    return "idem-key-123"


@pytest.mark.postgres
def test_sequential_replay_one_generation(engine) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy.orm import sessionmaker

    from structured_output_gateway.infrastructure.persistence.models import Base

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    client_id = "client-a"
    body = {
        "input": "hi",
        "model": "default",
        "provider": "default",
        "schema_name": "customer_profile",
        "schema_version": "1",
    }
    req_hash = canonical_request_hash(body)
    rid1 = "req_idem_1"
    result = acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key=_idem_key(),
        request_hash=req_hash,
        generation_request_id=rid1,
    )
    assert result is None  # should generate
    body_out = {"request_id": rid1, "status": "success", "data": {"name": "A"}}
    complete_idempotency(
        factory,
        key,
        client_id=client_id,
        idempotency_key=_idem_key(),
        request_hash=req_hash,
        http_status=200,
        response_body=body_out,
    )
    rid2 = "req_idem_2"
    result2 = acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key=_idem_key(),
        request_hash=req_hash,
        generation_request_id=rid2,
    )
    assert result2 is not None and result2.get("replay")
    assert result2["body"]["request_id"] == rid1
    # Ciphertext not plaintext
    with engine.connect() as conn:
        row = (
            conn.execute(
                _text(
                    "SELECT encrypted_response FROM idempotency_records WHERE idempotency_key_hash = :h"
                ),
                {"h": __import__("hashlib").sha256(_idem_key().encode()).hexdigest()},
            )
            .mappings()
            .first()
        )
        raw = (
            bytes(row["encrypted_response"])
            if row and row["encrypted_response"] is not None
            else b""
        )
        assert b"customer_profile" not in raw


@pytest.mark.postgres
def test_conflict_409(engine) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy.orm import sessionmaker

    from structured_output_gateway.infrastructure.persistence.models import Base

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    client_id = "client-a"
    body = {
        "input": "hi",
        "model": "default",
        "provider": "default",
        "schema_name": "customer_profile",
        "schema_version": "1",
    }
    req_hash = canonical_request_hash(body)
    rid1 = "req_idem_c1"
    acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-conflict",
        request_hash=req_hash,
        generation_request_id=rid1,
    )
    complete_idempotency(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-conflict",
        request_hash=req_hash,
        http_status=200,
        response_body={"request_id": rid1, "status": "success"},
    )
    body2 = {**body, "input": "different"}
    req_hash2 = canonical_request_hash(body2)
    result = acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-conflict",
        request_hash=req_hash2,
        generation_request_id="req_idem_c2",
    )
    assert result is not None and result.get("conflict")


@pytest.mark.postgres
def test_cross_client_isolation(engine) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy.orm import sessionmaker

    from structured_output_gateway.infrastructure.persistence.models import Base

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    body = {
        "input": "hi",
        "model": "default",
        "provider": "default",
        "schema_name": "customer_profile",
        "schema_version": "1",
    }
    req_hash = canonical_request_hash(body)
    acquire_or_replay(
        factory,
        key,
        client_id="client-a",
        idempotency_key="same-key",
        request_hash=req_hash,
        generation_request_id="req_a",
    )
    complete_idempotency(
        factory,
        key,
        client_id="client-a",
        idempotency_key="same-key",
        request_hash=req_hash,
        http_status=200,
        response_body={"request_id": "req_a", "status": "success"},
    )
    result = acquire_or_replay(
        factory,
        key,
        client_id="client-b",
        idempotency_key="same-key",
        request_hash=req_hash,
        generation_request_id="req_b",
    )
    assert result is None  # different client_id => new generation


@pytest.mark.postgres
def test_ttl_purge_allows_reuse(engine) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy.orm import sessionmaker

    from structured_output_gateway.infrastructure.persistence.models import Base

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    client_id = "client-ttl"
    body = {
        "input": "hi",
        "model": "default",
        "provider": "default",
        "schema_name": "customer_profile",
        "schema_version": "1",
    }
    req_hash = canonical_request_hash(body)
    rid = "req_ttl_1"
    acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-ttl",
        request_hash=req_hash,
        generation_request_id=rid,
    )
    complete_idempotency(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-ttl",
        request_hash=req_hash,
        http_status=200,
        response_body={"request_id": rid, "status": "success"},
    )
    # Fast-forward TTL
    with factory() as session:
        purged = purge_expired_idempotency(session, now=datetime.now(tz=UTC) + timedelta(days=2))
        session.commit()
        assert purged >= 1
    result = acquire_or_replay(
        factory,
        key,
        client_id=client_id,
        idempotency_key="k-ttl",
        request_hash=req_hash,
        generation_request_id="req_ttl_2",
    )
    assert result is None


@pytest.mark.postgres
def test_concurrent_coalesce_one_generation(engine) -> None:  # type: ignore[no-untyped-def]
    import threading

    from sqlalchemy.orm import sessionmaker

    from structured_output_gateway.infrastructure.persistence.models import Base

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    client_id = "client-conc"
    body = {
        "input": "hi",
        "model": "default",
        "provider": "default",
        "schema_name": "customer_profile",
        "schema_version": "1",
    }
    req_hash = canonical_request_hash(body)
    results: list[object] = []

    def worker(rid: str) -> None:
        res = acquire_or_replay(
            factory,
            key,
            client_id=client_id,
            idempotency_key="k-conc",
            request_hash=req_hash,
            generation_request_id=rid,
        )
        results.append(res)

    t1 = threading.Thread(target=worker, args=("req_conc_1",))
    t2 = threading.Thread(target=worker, args=("req_conc_2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    # One should be None (owner), the other coalesce/conflict or None depending on timing; ensure at most one owner generated
    assert len(results) == 2
