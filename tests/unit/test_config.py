"""Unit tests for application settings loaded from the environment."""

from pathlib import Path

import pytest
from pydantic_settings import SettingsConfigDict

from structured_output_gateway.config import AppSettings

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ENV_EXAMPLE = _REPO_ROOT / ".env.example"
_EXAMPLE_KEYS = ["sk-gateway-demo-key-12345", "sk-gateway-prod-key-67890"]
# Same comma-separated value injected by docker-compose.yml.
_COMPOSE_API_KEYS = "sk-gateway-demo-key-12345,sk-gateway-prod-key-67890"


def test_app_settings_loads_api_keys_from_env_example(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEYS", raising=False)

    class EnvExampleSettings(AppSettings):
        model_config = SettingsConfigDict(
            env_file=_ENV_EXAMPLE,
            env_file_encoding="utf-8",
            extra="ignore",
        )

    settings = EnvExampleSettings()
    assert settings.api_keys == _EXAMPLE_KEYS
    # Present only in .env.example, so this checks that the file itself was loaded.
    assert settings.openai_api_key == "your-openai-api-key-here"


def test_app_settings_loads_compose_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEYS", _COMPOSE_API_KEYS)
    settings = AppSettings()
    assert settings.api_keys == _EXAMPLE_KEYS


def test_app_settings_loads_json_list_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "API_KEYS",
        '["sk-gateway-demo-key-12345","sk-gateway-prod-key-67890"]',
    )
    settings = AppSettings()
    assert settings.api_keys == _EXAMPLE_KEYS
