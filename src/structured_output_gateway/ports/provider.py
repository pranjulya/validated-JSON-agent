from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Protocol, cast, runtime_checkable

from structured_output_gateway.domain.failures import Failure
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.ports.time import CancellationToken


class FrozenJSONArray(tuple[Any, ...]):
    """Immutable marker for a value that entered the port as a JSON array."""


def _deep_freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _deep_freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return FrozenJSONArray(_deep_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_deep_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_deep_freeze(item) for item in value)
    return value


def thaw_json_value(value: Any) -> Any:
    """Return plain JSON containers while rejecting non-JSON container types."""
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings")
            result[key] = thaw_json_value(item)
        return result
    if isinstance(value, FrozenJSONArray):
        return [thaw_json_value(item) for item in value]
    if isinstance(value, (tuple, set, frozenset)):
        raise TypeError("non-JSON container")
    return value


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
    retry_after_seconds: float | None = None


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
    schema_name: str = "gateway_schema"
    temperature: float = 0.0

    def __post_init__(self) -> None:
        if self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be positive")
        if self.deadline.tzinfo is None or self.deadline.utcoffset() is None:
            raise ValueError("deadline must be timezone-aware")
        object.__setattr__(
            self,
            "messages",
            tuple(cast(Mapping[str, str], _deep_freeze(message)) for message in self.messages),
        )
        object.__setattr__(
            self,
            "json_schema",
            cast(Mapping[str, Any], _deep_freeze(self.json_schema)),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderSuccess:
    payload: Mapping[str, Any] | None
    text: str | None
    usage: Usage
    provider_request_id: str | None
    finish_reason: str | None
    refused: bool

    def __post_init__(self) -> None:
        if self.payload is not None:
            object.__setattr__(
                self,
                "payload",
                cast(Mapping[str, Any], _deep_freeze(self.payload)),
            )


type ProviderOutcome = ProviderSuccess | ProviderError


@dataclass(frozen=True, slots=True)
class ResilientOutcome:
    result: ProviderOutcome
    provider_calls: int
    provider_retries: int
    terminal_failure: Failure | None = None


@runtime_checkable
class LLMProvider(Protocol):
    def generate(self, request: ProviderRequest) -> ProviderOutcome:
        """Return a normalized provider success or failure."""
        ...


@runtime_checkable
class ResilientProvider(Protocol):
    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        """Execute a bounded resilient provider call."""
        ...
