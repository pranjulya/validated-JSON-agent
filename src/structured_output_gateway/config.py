"""Typed application configuration."""

import json
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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
        default=["sk-gateway-demo-key-12345", "sk-gateway-prod-key-67890"],
        description="Allowlist of valid static Bearer API keys",
    )
    idempotency_encryption_key: str = Field(
        default="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        description="32-byte hex key for AES-GCM idempotency payload encryption",
    )

    # Provider Configuration
    openai_api_key: str = Field(default="mock-openai-key")
    openai_base_url: str = Field(default="https://api.openai.com/v1")
    default_model_alias: str = Field(default="gpt-4o-mini")

    # Database
    database_url: str = Field(default="sqlite+aiosqlite:///:memory:")

    # Budgets & Limits
    request_deadline_seconds: float = Field(default=60.0)
    max_payload_bytes: int = Field(default=102400)  # 100 KiB

    @field_validator("api_keys", mode="before")
    @classmethod
    def parse_api_keys(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            text = v.strip()
            if text.startswith("["):
                return _parse_json_api_keys(text)
            return [key.strip() for key in text.split(",") if key.strip()]
        return v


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
