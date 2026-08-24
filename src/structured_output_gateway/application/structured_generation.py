from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.application.pipeline import run_pipeline
from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.domain.prompt_builder import PromptBuilder
from structured_output_gateway.domain.registry import SchemaKey, SchemaRegistry
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderRequest,
    ResilientOutcome,
    ResilientProvider,
    Usage,
)
from structured_output_gateway.ports.time import CancellationToken, Clock, IdFactory


@dataclass(frozen=True, slots=True)
class GenerationResult:
    request_id: str
    schema_name: str
    schema_version: str
    model: CanonicalModel
    canonical_json: str
    attempts: int
    provider_calls: int
    usage: Usage | None
    provider_retries: int = 0
    validation_retries: int = 0
    repaired: bool = False

    @property
    def logical_attempts(self) -> int:
        return self.attempts


@dataclass(frozen=True, slots=True)
class GenerationFailure:
    request_id: str
    schema_name: str
    schema_version: str
    failure: Failure
    attempts: int
    provider_calls: int
    usage: Usage | None
    provider_retries: int = 0
    validation_retries: int = 0
    repaired: bool = False

    @property
    def logical_attempts(self) -> int:
        return self.attempts


type GenerationOutcome = GenerationResult | GenerationFailure


class _PassthroughResilientProvider:
    """Keep Phase 8 provider fakes compatible without adding retry behavior."""

    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        del budget, cancelled
        result = self._provider.generate(request)
        terminal_failure = (
            FailureClassifier.classify(result) if isinstance(result, ProviderError) else None
        )
        return ResilientOutcome(
            result=result,
            provider_calls=1,
            provider_retries=0,
            terminal_failure=terminal_failure,
        )


class StructuredGenerationService:
    def __init__(
        self,
        *,
        registry: SchemaRegistry,
        provider: LLMProvider | None = None,
        resilient_provider: ResilientProvider | None = None,
        clock: Clock,
        id_factory: IdFactory,
        max_output_tokens: int = 4000,
        deadline_seconds: int = 60,
    ) -> None:
        if (provider is None) == (resilient_provider is None):
            raise ValueError("provide exactly one provider")
        if provider is not None:
            resolved_provider: ResilientProvider = _PassthroughResilientProvider(provider)
        else:
            assert resilient_provider is not None
            resolved_provider = resilient_provider
        self._registry = registry
        self._provider = resolved_provider
        self._clock = clock
        self._id_factory = id_factory
        self._max_output_tokens = max_output_tokens
        self._deadline_seconds = deadline_seconds

    def generate(self, command: GenerationCommand) -> GenerationOutcome:
        request_id = self._id_factory.request_id()
        try:
            key = SchemaKey(name=command.schema_name, version=command.schema_version)
        except Exception as exc:
            failure = FailureClassifier.classify(exc)
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=0,
                usage=None,
            )
        try:
            definition = self._registry.resolve(key)
        except Exception as exc:
            failure = FailureClassifier.classify(exc)
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=0,
                usage=None,
            )

        deadline = self._clock.now() + timedelta(seconds=self._deadline_seconds)
        budget = RetryBudget(deadline=deadline)

        prompt = PromptBuilder.initial(definition, command.input)
        provider_request = ProviderRequest(
            messages=(
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ),
            json_schema=dict(definition.provider_schema),
            model_alias=command.model_alias,
            max_output_tokens=self._max_output_tokens,
            deadline=deadline,
            schema_name=f"{definition.key.name}_v{definition.key.version}",
        )

        resilient_outcome = self._provider.generate(provider_request, budget)
        outcome = resilient_outcome.result
        if isinstance(outcome, ProviderError):
            failure = resilient_outcome.terminal_failure or FailureClassifier.classify(outcome)
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=resilient_outcome.provider_calls,
                usage=None,
                provider_retries=resilient_outcome.provider_retries,
            )

        try:
            result = run_pipeline(outcome, definition, command.input)
        except Exception as exc:
            failure = FailureClassifier.classify(exc)
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=resilient_outcome.provider_calls,
                usage=outcome.usage,
                provider_retries=resilient_outcome.provider_retries,
            )

        return GenerationResult(
            request_id=request_id,
            schema_name=command.schema_name,
            schema_version=command.schema_version,
            model=result.model,
            canonical_json=result.canonical_json,
            attempts=1,
            provider_calls=resilient_outcome.provider_calls,
            usage=outcome.usage,
            provider_retries=resilient_outcome.provider_retries,
        )
