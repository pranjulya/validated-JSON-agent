from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Protocol, cast, runtime_checkable


def _deep_freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _deep_freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_deep_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_deep_freeze(item) for item in value)
    return value


def _freeze_payload(value: Any) -> Any:
    """Freeze JSON objects without turning arrays into tuples.

    Tuples stay tuples so the parser can reject them as non-JSON.
    """
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_payload(item) for key, item in value.items()})
    if isinstance(value, list):
        return [_freeze_payload(item) for item in value]
    return value


def to_json_data(value: Any) -> Any:
    """Undo MappingProxyType/tuple freeze into JSON-serializable dict/list."""
    if isinstance(value, Mapping):
        return {key: to_json_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_data(item) for item in value]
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
                cast(Mapping[str, Any], _freeze_payload(self.payload)),
            )


type ProviderOutcome = ProviderSuccess | ProviderError


@runtime_checkable
class LLMProvider(Protocol):
    def generate(self, request: ProviderRequest) -> ProviderOutcome:
        """Return a normalized provider success or failure."""
        ...
