"""Settings must load from the documented env formats (README, .env.example, compose)."""

from pathlib import Path

import pytest

from structured_output_gateway.config import AppSettings


def test_api_keys_comma_separated_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEYS", "sk-a, sk-b,sk-c")
    settings = AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.api_keys == ["sk-a", "sk-b", "sk-c"]


def test_api_keys_comma_separated_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEYS", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("API_KEYS=sk-gateway-demo-key-12345,sk-gateway-prod-key-67890\n")
    settings = AppSettings(_env_file=env_file)  # type: ignore[call-arg]
    assert settings.api_keys == ["sk-gateway-demo-key-12345", "sk-gateway-prod-key-67890"]


def test_env_example_loads() -> None:
    env_example = Path(__file__).resolve().parents[2] / ".env.example"
    settings = AppSettings(_env_file=env_example)  # type: ignore[call-arg]
    assert "sk-gateway-demo-key-12345" in settings.api_keys
