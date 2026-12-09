"""Regression tests for blank bearer tokens and API-key allowlist checks."""

import hashlib
import hmac

import pytest
from pydantic import ValidationError

from structured_output_gateway.api import dependencies as deps
from structured_output_gateway.api.dependencies import authenticate_client
from structured_output_gateway.config import AppSettings
from structured_output_gateway.domain.failures import FailureCode, GatewayError


def _text(value: str | bytes) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value


def _client_id(token: str) -> str:
    """Full-key HMAC, matching authenticate_client."""
    return hmac.new(
        deps._settings.idempotency_encryption_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def test_env_json_allowlist_rejects_blank_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    """API_KEYS='["", "sk-real-key"]' must not load an empty allowlist entry."""
    monkeypatch.setenv("API_KEYS", '["", "sk-real-key"]')
    with pytest.raises(ValidationError):
        AppSettings()


def test_empty_allowlist_is_rejected() -> None:
    with pytest.raises(ValidationError):
        AppSettings(api_keys=[])


def test_whitespace_only_allowlist_entry_is_rejected() -> None:
    with pytest.raises(ValidationError):
        AppSettings(api_keys=["   ", "sk-real-key"])


def test_comma_separated_blank_entry_is_rejected() -> None:
    with pytest.raises(ValidationError):
        AppSettings.model_validate({"api_keys": "sk-real-key,,sk-other-key"})


def test_allowlist_entries_are_stripped() -> None:
    from_csv = AppSettings.model_validate({"api_keys": " sk-a , sk-b "})
    assert from_csv.api_keys == ["sk-a", "sk-b"]

    from_list = AppSettings(api_keys=[" sk-a ", "sk-b"])
    assert from_list.api_keys == ["sk-a", "sk-b"]


@pytest.mark.parametrize("authorization", ["Bearer ", "Bearer \t"])
async def test_blank_bearer_token_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    authorization: str,
) -> None:
    """A token that strips to empty is an authentication failure.

    This holds even when the process allowlist itself contains "".
    """
    monkeypatch.setattr(deps._settings, "api_keys", ["", "sk-real-key"])
    with pytest.raises(GatewayError) as exc_info:
        await authenticate_client(authorization=authorization)
    assert exc_info.value.code == FailureCode.AUTHENTICATION_FAILED


async def test_match_compares_every_key_with_compare_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Membership must use hmac.compare_digest and must not return on first match."""
    keys = ["sk-first-key-aaaa", "sk-second-key-bbbb"]
    monkeypatch.setattr(deps._settings, "api_keys", keys)
    seen: list[tuple[str, str]] = []
    real_compare = hmac.compare_digest

    def spy(left: str | bytes, right: str | bytes) -> bool:
        seen.append((_text(left), _text(right)))
        if isinstance(left, str) and isinstance(right, str):
            return real_compare(left, right)
        if isinstance(left, bytes) and isinstance(right, bytes):
            return real_compare(left, right)
        raise TypeError("compare_digest arguments must both be str or both be bytes")

    monkeypatch.setattr(hmac, "compare_digest", spy)
    client_id = await authenticate_client(authorization="Bearer sk-first-key-aaaa")

    assert client_id == _client_id("sk-first-key-aaaa")
    assert seen == [
        ("sk-first-key-aaaa", keys[0]),
        ("sk-first-key-aaaa", keys[1]),
    ]


async def test_empty_allowlist_rejects_after_one_dummy_compare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(deps._settings, "api_keys", [])
    seen: list[tuple[str, str]] = []

    def spy(left: str | bytes, right: str | bytes) -> bool:
        seen.append((_text(left), _text(right)))
        return True

    monkeypatch.setattr(hmac, "compare_digest", spy)
    with pytest.raises(GatewayError) as exc_info:
        await authenticate_client(authorization="Bearer sk-real-key")

    assert exc_info.value.code == FailureCode.AUTHENTICATION_FAILED
    assert len(seen) == 1
    assert seen[0][0] == "sk-real-key"


async def test_valid_bearer_token_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps._settings, "api_keys", ["sk-real-key"])
    client_id = await authenticate_client(authorization="Bearer sk-real-key")
    assert client_id == _client_id("sk-real-key")


async def test_unknown_bearer_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps._settings, "api_keys", ["sk-real-key", "sk-other-key"])
    with pytest.raises(GatewayError) as exc_info:
        await authenticate_client(authorization="Bearer sk-nope")
    assert exc_info.value.code == FailureCode.AUTHENTICATION_FAILED
