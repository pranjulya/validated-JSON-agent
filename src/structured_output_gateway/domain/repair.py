from __future__ import annotations

import hashlib


def no_progress_signature(*, payload_bytes: bytes, issue_codes: tuple[str, ...]) -> str:
    codes = ",".join(sorted(set(issue_codes)))
    return hashlib.sha256(payload_bytes + b"\x1f" + codes.encode("utf-8")).hexdigest()


def truncate_prior_output(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    sliced = raw[:max_bytes]
    return sliced.decode("utf-8", errors="ignore")
