"""Unit tests for AES-256-GCM payload encryption."""

import pytest
from cryptography.exceptions import InvalidTag

from structured_output_gateway.infrastructure.persistence.encryption import (
    PayloadEncryptor,
    build_idempotency_aad,
)

VALID_32_BYTE_HEX = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def test_encrypt_and_decrypt_roundtrip() -> None:
    encryptor = PayloadEncryptor(VALID_32_BYTE_HEX)
    message = '{"invoice_number": "INV-100", "total": "500.00"}'

    ciphertext = encryptor.encrypt(message)
    assert ciphertext != message

    decrypted = encryptor.decrypt(ciphertext)
    assert decrypted == message


def test_invalid_key_length_raises_error() -> None:
    with pytest.raises(ValueError):
        PayloadEncryptor("short_key_123")


def test_ciphertext_is_bound_to_caller_and_request() -> None:
    encryptor = PayloadEncryptor(VALID_32_BYTE_HEX)
    message = '{"email": "bruce@wayne.com"}'
    aad = build_idempotency_aad("client-a", "idem-hash", "request-hash")
    ciphertext = encryptor.encrypt(message, aad)

    assert encryptor.decrypt(ciphertext, aad) == message

    other_caller = build_idempotency_aad("client-b", "idem-hash", "request-hash")
    other_body = build_idempotency_aad("client-a", "idem-hash", "other-request")
    with pytest.raises(InvalidTag):
        encryptor.decrypt(ciphertext, other_caller)
    with pytest.raises(InvalidTag):
        encryptor.decrypt(ciphertext, other_body)
    with pytest.raises(InvalidTag):
        encryptor.decrypt(ciphertext, None)
