"""FastAPI dependency injection providers."""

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

# Compared once when the allowlist is empty so the check still touches compare_digest.
_DUMMY_API_KEY = b"structured-output-gateway-dummy-api-key"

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


def _allowlist_contains(token: str, api_keys: list[str]) -> bool:
    """Return whether token equals any key. Every key is compared; no early return."""
    token_bytes = token.encode("utf-8")
    if not api_keys:
        hmac.compare_digest(token_bytes, _DUMMY_API_KEY)
        return False

    matched = False
    for key in api_keys:
        if hmac.compare_digest(token_bytes, key.encode("utf-8")):
            matched = True
    return matched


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
    # Blank tokens fail before the allowlist scan, including when "" is configured.
    if not token or not _allowlist_contains(token, _settings.api_keys):
        raise GatewayError(
            code=FailureCode.AUTHENTICATION_FAILED,
            message="Provided API key is not authorized.",
        )

    # Return client identifier
    return f"client_{token[:8]}"
