"""Core domain types and value objects for the Structured Output Gateway."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class LifecycleState(StrEnum):
    """Lifecycle state of a registered schema version."""

    ACTIVE = "active"
    DEPRECATED = "deprecated"
    DISABLED = "disabled"


class AttemptKind(StrEnum):
    """Nature of a provider attempt."""

    INITIAL = "INITIAL"
    VALIDATION_REPAIR = "VALIDATION_REPAIR"
    PROVIDER_RETRY = "PROVIDER_RETRY"


class RetryDisposition(StrEnum):
    """Outcome decision for a failed attempt."""

    NONE = "NONE"
    PROVIDER_RETRY = "PROVIDER_RETRY"
    VALIDATION_REPAIR = "VALIDATION_REPAIR"
    STOP = "STOP"


class RequestStatus(StrEnum):
    """Terminal or in-progress state of a generation request."""

    RECEIVED = "RECEIVED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class SchemaKey:
    """Immutable identity for a schema and its version."""

    name: str
    version: str

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Schema name cannot be empty")
        if not self.version or not self.version.strip():
            raise ValueError("Schema version cannot be empty")
        if not self.version.isdigit() or int(self.version) < 1:
            raise ValueError(
                f"Schema version must be a positive integer string, got '{self.version}'"
            )

    @property
    def version_int(self) -> int:
        return int(self.version)

    def __str__(self) -> str:
        return f"{self.name}:{self.version}"


@dataclass(frozen=True)
class ValidationIssue:
    """A safe, structured validation failure detail."""

    code: str
    path: str | None = None
    message: str | None = None
    repairable: bool = True
    layer: str = "SCHEMA"

    def to_safe_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"code": self.code}
        if self.path is not None:
            result["path"] = self.path
        if self.message is not None:
            result["message"] = self.message
        return result


@dataclass(frozen=True)
class UsageMetrics:
    """Token usage and latency metrics for an attempt or full request."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float = 0.0


@dataclass(frozen=True)
class GenerationCommand:
    """Application-level command to generate structured output."""

    schema_name: str
    schema_version: str
    input_text: str
    provider_alias: str = "default"
    model_alias: str = "default"
    client_id: str = "anonymous"
    request_id: str = ""
    idempotency_key: str | None = None
    correlation_id: str | None = None


@dataclass(frozen=True)
class GenerationMetadata:
    """Metadata returned in successful responses."""

    logical_attempts: int
    provider_calls: int
    validation_retries: int
    provider_retries: int
    repaired: bool


@dataclass(frozen=True)
class GenerationResult:
    """Final trusted generation result."""

    request_id: str
    schema_name: str
    schema_version: str
    data: dict[str, Any]
    metadata: GenerationMetadata
    usage: UsageMetrics
