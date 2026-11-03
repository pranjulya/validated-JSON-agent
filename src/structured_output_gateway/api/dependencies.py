"""FastAPI dependency injection providers."""

from collections.abc import AsyncGenerator

from fastapi import Header

from structured_output_gateway.config import AppSettings
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import SchemaRegistry, create_default_registry
from structured_output_gateway.infrastructure.persistence.database import (
    Database,
    uses_in_memory,
)
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
    SQLAlchemyGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.openai_adapter import (
    OpenAIStructuredOutputAdapter,
)
from structured_output_gateway.ports.provider import LLMProviderPort
from structured_output_gateway.ports.repository import GenerationRepositoryPort

_settings = AppSettings()
_registry = create_default_registry()
_repository: GenerationRepositoryPort | None = (
    InMemoryGenerationRepository() if uses_in_memory(_settings.database_url) else None
)
_database: Database | None = None
_provider: LLMProviderPort = OpenAIStructuredOutputAdapter(
    api_key=_settings.openai_api_key,
    base_url=_settings.openai_base_url,
    default_model=_settings.default_model_alias,
)


def get_settings() -> AppSettings:
    return _settings


def get_registry() -> SchemaRegistry:
    return _registry


def get_database() -> Database | None:
    """Lazily create the engine so importing the app never opens a connection."""
    global _database
    if _repository is None and _database is None:
        _database = Database(_settings.database_url)
    return _database


async def get_repository() -> AsyncGenerator[GenerationRepositoryPort, None]:
    """Yield the in-memory repository, or a SQLAlchemy repository bound to a fresh session."""
    if _repository is not None:
        yield _repository
        return
    database = get_database()
    assert database is not None
    async with database.sessions() as session:
        yield SQLAlchemyGenerationRepository(session)


def persistence_backend() -> str:
    return "in_memory" if _repository is not None else "sql"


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

    # Return client identifier
    return f"client_{token[:8]}"
