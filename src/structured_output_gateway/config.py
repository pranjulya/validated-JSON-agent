"""Typed application configuration."""

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Published demo values. Development may keep using them. Production must not start with them.
_PUBLISHED_API_KEYS: tuple[str, ...] = (
    "sk-gateway-demo-key-12345",
    "sk-gateway-prod-key-67890",
)
_PUBLISHED_API_KEY_SET = frozenset(_PUBLISHED_API_KEYS)
_PUBLISHED_AES_KEY = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _default_api_keys() -> list[str]:
    return list(_PUBLISHED_API_KEYS)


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
        default_factory=_default_api_keys,
        description="Allowlist of valid static Bearer API keys",
    )
    idempotency_encryption_key: str = Field(
        default=_PUBLISHED_AES_KEY,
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
            return [k.strip() for k in v.split(",") if k.strip()]
        return v

    @field_validator("api_keys")
    @classmethod
    def refuse_default_api_keys_in_production(
        cls, value: list[str], info: ValidationInfo
    ) -> list[str]:
        if info.data.get("app_env") == "production" and any(
            key in _PUBLISHED_API_KEY_SET for key in value
        ):
            raise ValueError(
                "APP_ENV=production refuses the hardcoded default API keys. "
                "Set API_KEYS to values other than the published demo keys."
            )
        return value

    @field_validator("idempotency_encryption_key")
    @classmethod
    def refuse_default_aes_key_in_production(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("app_env") == "production" and value == _PUBLISHED_AES_KEY:
            raise ValueError(
                "APP_ENV=production refuses the hardcoded default AES key. "
                "Set IDEMPOTENCY_ENCRYPTION_KEY to a value other than the published default."
            )
        return value
