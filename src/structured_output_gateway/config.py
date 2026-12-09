"""Typed application configuration."""

import json
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_API_KEYS = ["sk-gateway-demo-key-12345", "sk-gateway-prod-key-67890"]
DEFAULT_ENCRYPTION_KEY = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
PLACEHOLDER_PROVIDER_KEYS = {"", "mock-key", "mock-openai-key", "your-openai-api-key-here"}


class AppSettings(BaseSettings):
    """Application configuration loaded from environment or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Structured Output Gateway"
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000)

    # Authentication & Security
    # NoDecode: pydantic-settings JSON-decodes list fields before validators run.
    # .env.example and docker-compose.yml set a comma-separated string, not a JSON array.
    api_keys: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_API_KEYS),
        description="Allowlist of valid static Bearer API keys",
    )
    idempotency_encryption_key: str = Field(
        default=DEFAULT_ENCRYPTION_KEY,
        description="32-byte hex key for AES-GCM idempotency payload encryption",
    )

    # Provider Configuration
    # "auto" uses OpenAI only when a real OPENAI_API_KEY is set, otherwise the offline mock.
    provider_mode: Literal["auto", "openai", "mock"] = Field(default="auto")
    openai_api_key: str = Field(default="mock-openai-key")
    openai_base_url: str = Field(default="https://api.openai.com/v1")
    default_model_alias: str = Field(default="gpt-4o-mini")

    # Database
    database_url: str = Field(default="sqlite+aiosqlite:///./gateway.db")

    # Budgets & Limits
    request_deadline_seconds: float = Field(default=60.0)
    max_payload_bytes: int = Field(default=102400)  # 100 KiB
    max_validation_repairs: int = Field(default=2)
    max_provider_retries: int = Field(default=2)
    max_total_provider_calls: int = Field(default=5)

    @field_validator("api_keys", mode="before")
    @classmethod
    def parse_api_keys(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            text = v.strip()
            if text.startswith("["):
                return _parse_json_api_keys(text)
            return [key.strip() for key in text.split(",") if key.strip()]
        return v

    @model_validator(mode="after")
    def reject_demo_secrets_in_production(self) -> "AppSettings":
        if self.app_env.lower() == "production":
            if set(self.api_keys) & set(DEFAULT_API_KEYS):
                raise ValueError("APP_ENV=production requires custom API_KEYS (demo keys in use).")
            if self.idempotency_encryption_key == DEFAULT_ENCRYPTION_KEY:
                raise ValueError("APP_ENV=production requires a custom IDEMPOTENCY_ENCRYPTION_KEY.")
        return self

    @property
    def use_mock_provider(self) -> bool:
        if self.provider_mode == "mock":
            return True
        if self.provider_mode == "openai":
            return False
        return self.openai_api_key.strip() in PLACEHOLDER_PROVIDER_KEYS


def _parse_json_api_keys(text: str) -> list[str]:
    """Parse an API_KEYS JSON array into a list of non-empty strings."""
    parsed: object = json.loads(text)
    if not isinstance(parsed, list):
        raise ValueError("API_KEYS JSON value must be a list of strings")
    keys: list[str] = []
    for item in parsed:
        if not isinstance(item, str):
            raise ValueError("API_KEYS JSON value must be a list of strings")
        stripped = item.strip()
        if stripped:
            keys.append(stripped)
    return keys
