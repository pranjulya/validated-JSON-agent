"""Configuration parsing and safety guards."""

import pytest
from pydantic import ValidationError

from structured_output_gateway.config import DEFAULT_ENCRYPTION_KEY, AppSettings


def test_api_keys_parse_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEYS", "key-a, key-b")
    assert AppSettings(_env_file=None).api_keys == ["key-a", "key-b"]  # type: ignore[call-arg]


def test_api_keys_parse_from_dotenv_file(tmp_path: pytest.TempPathFactory) -> None:
    env_file = tmp_path / ".env"  # type: ignore[operator]
    env_file.write_text("API_KEYS=sk-one,sk-two\n")
    assert AppSettings(_env_file=str(env_file)).api_keys == ["sk-one", "sk-two"]  # type: ignore[call-arg]


def test_production_rejects_demo_secrets() -> None:
    with pytest.raises(ValidationError):
        AppSettings(app_env="production")


def test_production_accepts_custom_secrets() -> None:
    settings = AppSettings(
        app_env="production",
        api_keys=["custom-key"],
        idempotency_encryption_key="ab" * 32,
    )
    assert settings.idempotency_encryption_key != DEFAULT_ENCRYPTION_KEY


@pytest.mark.parametrize(
    ("mode", "key", "expected_mock"),
    [
        ("auto", "", True),
        ("auto", "mock-key", True),
        ("auto", "sk-real-looking-key", False),
        ("mock", "sk-real-looking-key", True),
        ("openai", "", False),
    ],
)
def test_provider_mode_selection(mode: str, key: str, expected_mock: bool) -> None:
    settings = AppSettings(provider_mode=mode, openai_api_key=key)  # type: ignore[arg-type]
    assert settings.use_mock_provider is expected_mock
