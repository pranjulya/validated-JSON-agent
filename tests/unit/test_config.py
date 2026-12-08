"""Production must not start with the published default secrets."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from structured_output_gateway.config import AppSettings

_DEFAULT_API_KEYS = ["sk-gateway-demo-key-12345", "sk-gateway-prod-key-67890"]
_DEFAULT_AES_KEY = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
_CUSTOM_API_KEY = "sk-live-operator-key"
_CUSTOM_AES_KEY = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"


def _clear_secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("IDEMPOTENCY_ENCRYPTION_KEY", raising=False)


def test_production_refuses_unset_default_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """APP_ENV=production with API keys and AES key unset must not start."""
    monkeypatch.chdir(tmp_path)
    _clear_secret_env(monkeypatch)
    monkeypatch.setenv("APP_ENV", "production")

    with pytest.raises(ValidationError, match="hardcoded default"):
        AppSettings()


def test_production_refuses_each_published_api_key() -> None:
    for published_key in _DEFAULT_API_KEYS:
        with pytest.raises(ValidationError, match="hardcoded default API keys"):
            AppSettings(
                app_env="production",
                api_keys=[_CUSTOM_API_KEY, published_key],
                idempotency_encryption_key=_CUSTOM_AES_KEY,
            )


def test_production_refuses_published_aes_key() -> None:
    with pytest.raises(ValidationError, match="hardcoded default AES key"):
        AppSettings(
            app_env="production",
            api_keys=[_CUSTOM_API_KEY],
            idempotency_encryption_key=_DEFAULT_AES_KEY,
        )


def test_development_keeps_hardcoded_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _clear_secret_env(monkeypatch)

    settings = AppSettings()

    assert settings.app_env == "development"
    assert settings.api_keys == _DEFAULT_API_KEYS
    assert settings.idempotency_encryption_key == _DEFAULT_AES_KEY


def test_production_accepts_operator_supplied_secrets() -> None:
    settings = AppSettings(
        app_env="production",
        api_keys=[_CUSTOM_API_KEY],
        idempotency_encryption_key=_CUSTOM_AES_KEY,
    )

    assert settings.api_keys == [_CUSTOM_API_KEY]
    assert settings.idempotency_encryption_key == _CUSTOM_AES_KEY
