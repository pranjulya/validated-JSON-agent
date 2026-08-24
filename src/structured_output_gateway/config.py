from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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
            return tuple(parts)
        if isinstance(value, str):
            raw = [part.strip() for part in value.split(",")]
            return tuple(part for part in raw if part)
        msg = "api_keys must be a comma-separated string or sequence"
        raise ValueError(msg)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
