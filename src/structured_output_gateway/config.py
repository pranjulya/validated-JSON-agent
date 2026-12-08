"""Typed application configuration."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    api_keys: list[str] = Field(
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
        raw_items: list[object] = []
        if isinstance(v, str):
            raw_items.extend(v.split(","))
        elif isinstance(v, list):
            raw_items.extend(v)
        else:
            raise ValueError("api_keys must be a comma-separated string or a list of strings")

        keys: list[str] = []
        for item in raw_items:
            if not isinstance(item, str):
                raise ValueError("api_keys entries must be strings")
            key = item.strip()
            if not key:
                raise ValueError("api_keys must not contain blank entries")
            keys.append(key)
        if not keys:
            raise ValueError("api_keys allowlist must not be empty")
        return keys
