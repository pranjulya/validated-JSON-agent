"""Unit tests for AES-256-GCM payload encryption."""

import pytest

from structured_output_gateway.infrastructure.persistence.encryption import PayloadEncryptor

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
