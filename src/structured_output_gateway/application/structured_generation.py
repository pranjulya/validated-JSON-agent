from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import cast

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
    Usage,
)
from structured_output_gateway.ports.time import Clock, IdFactory, RandomSource, Sleeper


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


@dataclass(frozen=True, slots=True)
class GenerationFailure:
    request_id: str
    schema_name: str
    schema_version: str
    failure: Failure
    attempts: int
    provider_calls: int
    usage: Usage | None


type GenerationOutcome = GenerationResult | GenerationFailure


class StructuredGenerationService:
    def __init__(
        self,
        *,
        registry: SchemaRegistry,
        provider: LLMProvider,
        clock: Clock,
        id_factory: IdFactory,
        max_output_tokens: int = 4000,
        deadline_seconds: int = 60,
        sleeper: Sleeper | None = None,
        random_source: RandomSource | None = None,
    ) -> None:
        self._registry = registry
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._max_output_tokens = max_output_tokens
        self._deadline_seconds = deadline_seconds
        self._sleeper = sleeper
        self._random_source = random_source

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

        if self._sleeper is not None and self._random_source is not None:
            from structured_output_gateway.infrastructure.providers.resilience import (
                ResilientLLMProvider,
            )

            resilient = ResilientLLMProvider(
                self._provider, self._clock, self._sleeper, self._random_source
            )
            res = resilient.generate(provider_request, budget)
            if isinstance(res.result, ProviderError):
                failure = FailureClassifier.classify(res.result)
                if res.terminal_failure is not None:
                    failure = res.terminal_failure
                return GenerationFailure(
                    request_id=request_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    failure=failure,
                    attempts=1,
                    provider_calls=res.provider_calls,
                    usage=None,
                )
            from structured_output_gateway.ports.provider import ProviderSuccess

            assert isinstance(res.result, ProviderSuccess)
            outcome_resilient: ProviderSuccess = res.result
            try:
                result = run_pipeline(outcome_resilient, definition, command.input)
            except Exception as exc:
                failure = FailureClassifier.classify(exc)
                return GenerationFailure(
                    request_id=request_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    failure=failure,
                    attempts=1,
                    provider_calls=res.provider_calls,
                    usage=outcome_resilient.usage,
                )
            return GenerationResult(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                model=result.model,
                canonical_json=result.canonical_json,
                attempts=1,
                provider_calls=res.provider_calls,
                usage=outcome_resilient.usage,
            )

        outcome = self._provider.generate(provider_request)
        if isinstance(outcome, ProviderError):
            failure = FailureClassifier.classify(outcome)
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=1,
                usage=None,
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
                provider_calls=1,
                usage=cast(ProviderError, None) and None or outcome.usage,
            )

        return GenerationResult(
            request_id=request_id,
            schema_name=command.schema_name,
            schema_version=command.schema_version,
            model=result.model,
            canonical_json=result.canonical_json,
            attempts=1,
            provider_calls=1,
            usage=outcome.usage,
        )
