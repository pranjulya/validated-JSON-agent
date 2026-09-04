"""Port interfaces for LLM providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import UsageMetrics


@dataclass(frozen=True)
class ChatMessage:
    """A role-based chat message."""

    role: str
    content: str


@dataclass(frozen=True)
class ProviderRequest:
    """Provider-neutral request to generate structured output."""

    messages: list[ChatMessage]
    provider_safe_schema: dict[str, Any]
    model_alias: str
    temperature: float = 0.0
    max_tokens: int = 4000
    timeout_seconds: float = 60.0
    correlation_id: str | None = None


@dataclass(frozen=True)
class ProviderResponse:
    """Normalized provider outcome."""

    success: bool
    raw_text: str | None = None
    parsed_json: dict[str, Any] | None = None
    finish_reason: str | None = None
    provider_request_id: str | None = None
    failure_code: FailureCode | None = None
    error_message: str | None = None
    is_refusal: bool = False
    usage: UsageMetrics = UsageMetrics()


class LLMProviderPort(ABC):
    """Abstract port for LLM structured output generation."""

    @abstractmethod
    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        """Execute structured generation with provider."""
        raise NotImplementedError
