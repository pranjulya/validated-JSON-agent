from collections.abc import Mapping
from functools import lru_cache
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_DEFAULT_MODEL_ALIASES: dict[str, str] = {"default": "gpt-4o-mini"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "structured-output-gateway"
    environment: str = "local"
    log_level: str = "INFO"
    request_deadline_seconds: int = Field(default=60, ge=1, le=120)
    api_keys: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(), validation_alias="GATEWAY_API_KEYS"
    )
    provider_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "OPENAI_API_KEY", "GATEWAY_PROVIDER_API_KEY", "provider_api_key"
        ),
    )
    provider_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices("GATEWAY_PROVIDER_BASE_URL", "provider_base_url"),
    )
    provider_model_aliases: Annotated[Mapping[str, str], NoDecode] = Field(
        default_factory=lambda: dict(_DEFAULT_MODEL_ALIASES),
        validation_alias=AliasChoices("GATEWAY_MODEL_ALIASES", "provider_model_aliases"),
    )
    repair_prior_output_max_bytes: int = Field(default=8192, ge=1, le=65535)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    max_concurrency: int = Field(default=8, ge=1)
    max_input_bytes: int = Field(
        default=102400, ge=1, description="Max UTF-8 bytes for generation input"
    )
    database_url: str = Field(default="", validation_alias="GATEWAY_DATABASE_URL")
    input_hmac_key: str = Field(default="", validation_alias="GATEWAY_INPUT_HMAC_KEY")
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=5, ge=0)
    db_pool_timeout: int = Field(default=5, ge=1)
    request_retention_days: int = Field(default=30, ge=1)
    attempt_retention_days: int = Field(default=30, ge=1)
    idempotency_encryption_key: str = Field(
        default="", validation_alias="IDEMPOTENCY_ENCRYPTION_KEY"
    )
    idempotency_ttl_seconds: int = Field(default=86400, ge=1, le=604800)
    metrics_token: str = Field(default="", validation_alias="GATEWAY_METRICS_TOKEN")
    schema_allowlist: Annotated[Mapping[str, tuple[str, ...]], NoDecode] = Field(
        default_factory=dict, validation_alias="GATEWAY_SCHEMA_ALLOWLIST"
    )
    cors_origins: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(), validation_alias="GATEWAY_CORS_ORIGINS"
    )

    @field_validator("schema_allowlist", mode="before")
    @classmethod
    def _parse_schema_allowlist(cls, value: object) -> object:
        # Unset / empty means "no allowlist" (open). Anything explicitly
        # provided must parse as a JSON object; invalid config fails closed
        # at startup rather than silently degrading to allow-everything.
        if value is None or value == "":
            return {}
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return {}
            import json as _json

            try:
                parsed = _json.loads(raw)
            except Exception as exc:
                msg = f"GATEWAY_SCHEMA_ALLOWLIST is not valid JSON: {exc}"
                raise ValueError(msg) from exc
            if not isinstance(parsed, dict):
                msg = "GATEWAY_SCHEMA_ALLOWLIST must be a JSON object keyed by API key"
                raise ValueError(msg)
            return parsed
        if isinstance(value, dict):
            return value
        msg = "GATEWAY_SCHEMA_ALLOWLIST must be a JSON object or unset"
        raise ValueError(msg)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        if value is None or value == "":
            return ()
        if isinstance(value, str):
            return tuple(p.strip() for p in value.split(",") if p.strip())
        if isinstance(value, (list, tuple)):
            return tuple(str(x).strip() for x in value if str(x).strip())
        return value

    @field_validator("api_keys", mode="before")
    @classmethod
    def _parse_api_keys(cls, value: object) -> tuple[str, ...]:
        if value is None or value == "":
            return ()
        if isinstance(value, (list, tuple, set)):
            parts: list[str] = []
            for item in value:
                text = str(item).strip()
                if text:
                    parts.append(text)
            return tuple(dict.fromkeys(parts))
        if isinstance(value, str):
            raw = [part.strip() for part in value.split(",")]
            return tuple(dict.fromkeys(part for part in raw if part))
        msg = "api_keys must be a comma-separated string or sequence"
        raise ValueError(msg)

    @field_validator("provider_model_aliases", mode="before")
    @classmethod
    def _parse_model_aliases(cls, value: object) -> Mapping[str, str]:
        if value is None or value == "":
            return dict(_DEFAULT_MODEL_ALIASES)
        if isinstance(value, Mapping):
            parsed = {
                str(key).strip(): str(item).strip()
                for key, item in value.items()
                if str(key).strip() and str(item).strip()
            }
            return parsed or dict(_DEFAULT_MODEL_ALIASES)
        if isinstance(value, str):
            parsed_from_str: dict[str, str] = {}
            for part in value.split(","):
                token = part.strip()
                if not token:
                    continue
                if "=" not in token:
                    msg = "model aliases must be alias=model pairs"
                    raise ValueError(msg)
                alias, model = token.split("=", 1)
                alias, model = alias.strip(), model.strip()
                if alias and model:
                    parsed_from_str[alias] = model
            return parsed_from_str or dict(_DEFAULT_MODEL_ALIASES)
        msg = "provider_model_aliases must be a mapping or alias=model list"
        raise ValueError(msg)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
