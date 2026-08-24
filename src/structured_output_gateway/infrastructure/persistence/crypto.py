from __future__ import annotations

import base64
import hashlib
import json
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def verify_idempotency_encryption_key(key_b64: str) -> bytes:
    raw = base64.b64decode(key_b64, validate=True)
    if len(raw) != 32:
        msg = "IDEMPOTENCY_ENCRYPTION_KEY must decode to exactly 32 bytes"
        raise ValueError(msg)
    return raw


def verify_idempotency_key(raw: str) -> None:
    if _IDEMPOTENCY_KEY_RE.fullmatch(raw) is None:
        msg = "invalid Idempotency-Key format"
        raise ValueError(msg)


def idempotency_key_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def canonical_request_hash(body: dict[str, object]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def seal(key: bytes, *, client_id: str, request_hash: str, plaintext: bytes) -> bytes:
    aad = f"{client_id}\x1f{request_hash}".encode()
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, plaintext, aad)
    return nonce + ct


def open_seal(key: bytes, *, client_id: str, request_hash: str, blob: bytes) -> bytes:
    aad = f"{client_id}\x1f{request_hash}".encode()
    nonce = blob[:12]
    ct = blob[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct, aad)
