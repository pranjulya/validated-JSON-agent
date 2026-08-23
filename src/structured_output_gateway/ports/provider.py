from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable


class ProviderErrorKind(enum.StrEnum):
    auth = "auth"
    bad_request = "bad_request"
    rate_limit = "rate_limit"
    timeout = "timeout"
    unavailable = "unavailable"
    refusal = "refusal"
    content_policy = "content_policy"
    unknown = "unknown"


@dataclass(frozen=True, slots=True)
class ProviderError:
    kind: ProviderErrorKind
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self) -> None:
        if self.input_tokens < 0 or self.output_tokens < 0:
            raise ValueError("token usage must be non-negative")

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderRequest:
    messages: tuple[Mapping[str, str], ...]
    json_schema: Mapping[str, Any]
    model_alias: str
    max_output_tokens: int
    deadline: datetime
    temperature: float = 0.0

    def __post_init__(self) -> None:
        if self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be positive")
        if self.deadline.tzinfo is None or self.deadline.utcoffset() is None:
            raise ValueError("deadline must be timezone-aware")


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderSuccess:
    payload: Mapping[str, Any] | None
    text: str | None
    usage: Usage
    provider_request_id: str | None
    finish_reason: str | None
    refused: bool


type ProviderOutcome = ProviderSuccess | ProviderError


@runtime_checkable
class LLMProvider(Protocol):
    def generate(self, request: ProviderRequest) -> ProviderOutcome:
        """Return a normalized provider success or failure."""
        ...
