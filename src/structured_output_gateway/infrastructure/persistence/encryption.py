"""AES-256-GCM encryption utilities for sensitive cached payloads."""

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class PayloadEncryptor:
    """Encrypts and decrypts string payloads using AES-GCM with authenticated tags."""

    def __init__(self, hex_key: str) -> None:
        try:
            self._key_bytes = bytes.fromhex(hex_key)
            if len(self._key_bytes) != 32:
                raise ValueError("Key must be exactly 32 bytes (64 hex chars).")
            self._aesgcm = AESGCM(self._key_bytes)
        except Exception as err:
            raise ValueError(f"Invalid AES-256-GCM encryption key: {err}") from err

    def encrypt(self, plaintext: str) -> str:
        """Encrypt plaintext into base64-encoded nonce + ciphertext."""
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
        combined = nonce + ciphertext
        return base64.b64encode(combined).decode("utf-8")

    def decrypt(self, encrypted_b64: str) -> str:
        """Decrypt base64-encoded nonce + ciphertext into plaintext string."""
        raw = base64.b64decode(encrypted_b64)
        nonce = raw[:12]
        ciphertext = raw[12:]
        plaintext_bytes = self._aesgcm.decrypt(nonce, ciphertext, None)
        return plaintext_bytes.decode("utf-8")
