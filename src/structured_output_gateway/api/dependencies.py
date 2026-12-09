"""FastAPI dependency injection providers."""

import hashlib
import hmac

from fastapi import Header

from structured_output_gateway.config import AppSettings
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import SchemaRegistry, create_default_registry
from structured_output_gateway.infrastructure.observability.metrics import PrometheusTelemetry
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.demo_provider import DemoProvider
from structured_output_gateway.infrastructure.providers.openai_adapter import (
    OpenAIStructuredOutputAdapter,
)
from structured_output_gateway.infrastructure.providers.resilience import (
    ResilientProviderWrapper,
)
from structured_output_gateway.ports.provider import LLMProviderPort
from structured_output_gateway.ports.repository import GenerationRepositoryPort
from structured_output_gateway.ports.telemetry import TelemetryPort


def build_provider(settings: AppSettings) -> LLMProviderPort:
    """Offline demo provider without a real API key, otherwise OpenAI with transient retries."""
    if settings.use_mock_provider:
        return DemoProvider()
    return ResilientProviderWrapper(
        OpenAIStructuredOutputAdapter(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            default_model=settings.default_model_alias,
        ),
        max_transient_retries=settings.max_provider_retries,
    )


# Compared once when the allowlist is empty so the check still touches compare_digest.
_DUMMY_API_KEY = b"structured-output-gateway-dummy-api-key"

_settings = AppSettings()
_registry = create_default_registry()
_repository: GenerationRepositoryPort = InMemoryGenerationRepository()
_repository_overridden = False
_provider: LLMProviderPort = build_provider(_settings)
_telemetry: TelemetryPort = PrometheusTelemetry()


def get_settings() -> AppSettings:
    return _settings


def get_registry() -> SchemaRegistry:
    return _registry


def get_repository() -> GenerationRepositoryPort:
    return _repository


def get_provider() -> LLMProviderPort:
    return _provider


def get_telemetry() -> TelemetryPort:
    return _telemetry


def set_provider(provider: LLMProviderPort) -> None:
    global _provider
    _provider = provider


def set_repository(repo: GenerationRepositoryPort) -> None:
    global _repository, _repository_overridden
    _repository = repo
    _repository_overridden = True


def repository_is_overridden() -> bool:
    return _repository_overridden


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

    # Full-key HMAC. An 8-character prefix collides (both default keys are "sk-gatew").
    return hmac.new(
        _settings.idempotency_encryption_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
