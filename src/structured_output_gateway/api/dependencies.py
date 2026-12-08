"""FastAPI dependency injection providers."""

import hashlib
import hmac

from fastapi import Header

from structured_output_gateway.config import AppSettings
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import SchemaRegistry, create_default_registry
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.openai_adapter import (
    OpenAIStructuredOutputAdapter,
)
from structured_output_gateway.ports.provider import LLMProviderPort
from structured_output_gateway.ports.repository import GenerationRepositoryPort

_settings = AppSettings()
_registry = create_default_registry()
_repository: GenerationRepositoryPort = InMemoryGenerationRepository()
_provider: LLMProviderPort = OpenAIStructuredOutputAdapter(
    api_key=_settings.openai_api_key,
    base_url=_settings.openai_base_url,
    default_model=_settings.default_model_alias,
)


def get_settings() -> AppSettings:
    return _settings


def get_registry() -> SchemaRegistry:
    return _registry


def get_repository() -> GenerationRepositoryPort:
    return _repository


def get_provider() -> LLMProviderPort:
    return _provider


def set_provider(provider: LLMProviderPort) -> None:
    global _provider
    _provider = provider


def set_repository(repo: GenerationRepositoryPort) -> None:
    global _repository
    _repository = repo


async def authenticate_client(
    authorization: str | None = Header(default=None),
) -> str:
    """Validate Bearer API key against configured allowlist."""
    if not authorization:
        raise GatewayError(
            code=FailureCode.AUTHENTICATION_FAILED,
            message="Missing Authorization header.",
        )

    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise GatewayError(
            code=FailureCode.AUTHENTICATION_FAILED,
            message="Invalid Authorization format. Expected 'Bearer <key>'.",
        )

    token = parts[1].strip()
    if token not in _settings.api_keys:
        raise GatewayError(
            code=FailureCode.AUTHENTICATION_FAILED,
            message="Provided API key is not authorized.",
        )

    # Full-key HMAC. An 8-character prefix collides (both default keys are "sk-gatew").
    return hmac.new(
        _settings.idempotency_encryption_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
