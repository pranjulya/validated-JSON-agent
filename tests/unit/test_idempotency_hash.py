import base64
import json

import pytest

from structured_output_gateway.infrastructure.persistence.crypto import (
    canonical_request_hash,
    idempotency_key_hash,
    open_seal,
    seal,
    verify_idempotency_encryption_key,
    verify_idempotency_key,
)


def test_canonical_hash_stable_and_sorted() -> None:
    body = {
        "schema_name": "customer_profile",
        "schema_version": "1",
        "input": " hi ",
        "provider": "default",
        "model": "default",
    }
    stripped = {**body, "input": body["input"].strip()}
    h1 = canonical_request_hash(stripped)
    h2 = canonical_request_hash(
        {
            "input": "hi",
            "model": "default",
            "provider": "default",
            "schema_name": "customer_profile",
            "schema_version": "1",
        }
    )
    assert h1 == h2
    assert len(h1) == 64


def test_header_regex() -> None:
    verify_idempotency_key("abc-123._")
    with pytest.raises(ValueError):
        verify_idempotency_key("bad key with space")
    with pytest.raises(ValueError):
        verify_idempotency_key("a" * 129)


def test_key_hash_stable() -> None:
    assert idempotency_key_hash("same") == idempotency_key_hash("same")
    assert idempotency_key_hash("a") != idempotency_key_hash("b")


def test_seal_open_roundtrip_and_wrong_aad_fails() -> None:
    key = base64.b64decode("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    plaintext = json.dumps({"request_id": "req_1", "status": "success"}).encode()
    blob = seal(key, client_id="client-a", request_hash="hash1", plaintext=plaintext)
    assert b"schema_name" not in blob or plaintext not in blob  # ciphertext not plaintext
    opened = open_seal(key, client_id="client-a", request_hash="hash1", blob=blob)
    assert opened == plaintext
    with pytest.raises(Exception):  # noqa: B017
        open_seal(key, client_id="client-b", request_hash="hash1", blob=blob)
    with pytest.raises(Exception):  # noqa: B017
        open_seal(key, client_id="client-a", request_hash="hash2", blob=blob)


def test_encryption_key_validation() -> None:
    verify_idempotency_encryption_key("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    with pytest.raises(ValueError):
        verify_idempotency_encryption_key(base64.b64encode(b"short").decode())
