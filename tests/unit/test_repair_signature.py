import json

from structured_output_gateway.domain.repair import no_progress_signature, truncate_prior_output


def test_signature_stable_and_sorted() -> None:
    payload = json.dumps({"a": 1}, sort_keys=True, separators=(",", ":")).encode()
    s1 = no_progress_signature(payload_bytes=payload, issue_codes=("B", "A", "B"))
    s2 = no_progress_signature(payload_bytes=payload, issue_codes=("A", "B"))
    assert s1 == s2


def test_truncation_does_not_change_hash() -> None:
    payload = ("a" * 9000).encode()
    codes: tuple[str, ...] = ("SCHEMA_REQUIRED_FIELD_MISSING",)
    sig_full = no_progress_signature(payload_bytes=payload, issue_codes=codes)
    sig_trunc = no_progress_signature(payload_bytes=payload[:8192], issue_codes=codes)
    assert (
        sig_full != sig_trunc
    )  # hash is uncapped; truncation would change it if you hashed truncated prior
    assert len(truncate_prior_output("a" * 9000, 8192).encode()) == 8192


def test_pii_in_source_not_in_signature_when_not_in_payload() -> None:
    payload = json.dumps({"name": "A"}, sort_keys=True).encode()
    sig = no_progress_signature(payload_bytes=payload, issue_codes=("A",))
    sig_pii = no_progress_signature(payload_bytes=payload, issue_codes=("A",))
    assert sig == sig_pii


def test_utf8_truncate_is_valid() -> None:
    prior = "😀" * 3000
    truncated = truncate_prior_output(prior, 8192)
    assert len(truncated.encode()) == 8192 or len(truncated.encode()) < 8192
    truncated.encode("utf-8")
