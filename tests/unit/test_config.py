import pytest
from pydantic import ValidationError

from structured_output_gateway.config import Settings, clear_settings_cache, get_settings


def test_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "structured-output-gateway"
    assert settings.environment == "local"
    assert settings.log_level == "INFO"
    assert settings.request_deadline_seconds == 60
    assert settings.provider_api_key == ""
    assert settings.provider_base_url == "https://api.openai.com/v1"
    assert dict(settings.provider_model_aliases) == {"default": "gpt-4o-mini"}


def test_deadline_upper_bound_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(request_deadline_seconds=121, _env_file=None)


def test_deadline_lower_bound_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(request_deadline_seconds=0, _env_file=None)


def test_get_settings_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_settings_cache()
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REQUEST_DEADLINE_SECONDS", "90")
    settings = get_settings()
    assert settings.environment == "production"
    assert settings.request_deadline_seconds == 90
    clear_settings_cache()


def test_gateway_api_keys_environment_populates_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.setenv("GATEWAY_API_KEYS", " a, b,,")

    settings = Settings(_env_file=None)

    assert settings.api_keys == ("a", "b")


def test_openai_api_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    settings = Settings(_env_file=None)
    assert settings.provider_api_key == "sk-test"


def test_model_aliases_parse_from_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_MODEL_ALIASES", "default=gpt-4o-mini,fast=gpt-4o-mini")
    settings = Settings(_env_file=None)
    assert dict(settings.provider_model_aliases) == {
        "default": "gpt-4o-mini",
        "fast": "gpt-4o-mini",
    }


def test_empty_provider_key_is_allowed() -> None:
    settings = Settings(provider_api_key="", _env_file=None)
    assert settings.provider_api_key == ""
