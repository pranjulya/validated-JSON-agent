from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.application.pipeline import run_pipeline
from structured_output_gateway.domain.classifier import FailureClassifier
from structured_output_gateway.domain.failures import Failure, FailureCode
from structured_output_gateway.domain.policies import RetryBudget, RetryPolicy
from structured_output_gateway.domain.prompt_builder import FailureKind, PromptBuilder
from structured_output_gateway.domain.registry import SchemaKey, SchemaRegistry
from structured_output_gateway.domain.repair import no_progress_signature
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
        repair_prior_output_max_bytes: int = 8192,
        max_validation_repairs: int | None = None,
        sleeper: Sleeper | None = None,
        random_source: RandomSource | None = None,
    ) -> None:
        self._registry = registry
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._max_output_tokens = max_output_tokens
        self._deadline_seconds = deadline_seconds
        self._repair_max_bytes = repair_prior_output_max_bytes
        self._max_validation_repairs: int | None = max_validation_repairs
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

        effective_repairs = (
            self._max_validation_repairs if self._max_validation_repairs is not None else 0
        )
        effective_attempts = effective_repairs + 1 if effective_repairs else 1
        deadline = self._clock.now() + timedelta(seconds=self._deadline_seconds)
        budget = RetryBudget(
            deadline=deadline,
            validation_repairs_remaining=effective_repairs,
            logical_attempts_remaining=effective_attempts,
        )

        def _build_provider_request(messages: tuple[dict[str, str], ...]) -> ProviderRequest:
            return ProviderRequest(
                messages=messages,
                json_schema=dict(definition.provider_schema),
                model_alias=command.model_alias,
                max_output_tokens=self._max_output_tokens,
                deadline=deadline,
                schema_name=f"{definition.key.name}_v{definition.key.version}",
            )

        def _call_provider(messages: tuple[dict[str, str], ...]) -> Any:
            provider_request = _build_provider_request(messages)
            if self._sleeper is not None and self._random_source is not None:
                from structured_output_gateway.infrastructure.providers.resilience import (
                    ResilientLLMProvider,
                )

                resilient = ResilientLLMProvider(
                    self._provider, self._clock, self._sleeper, self._random_source
                )
                res = resilient.generate(provider_request, budget)
                if isinstance(res.result, ProviderError):
                    return res, res.result, res.terminal_failure, res.provider_calls
                return res, res.result, None, res.provider_calls
            outcome = self._provider.generate(provider_request)
            calls = 1
            if isinstance(outcome, ProviderError):
                failure = FailureClassifier.classify(outcome)
                return None, outcome, failure, calls
            return None, outcome, None, calls

        prompt = PromptBuilder.initial(definition, command.input)
        initial_messages: tuple[dict[str, str], ...] = (
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": prompt.user},
        )

        provider_res, provider_outcome, provider_failure, provider_calls_total = _call_provider(
            initial_messages
        )

        if isinstance(provider_outcome, ProviderError):
            failure = (
                provider_failure
                if provider_failure is not None
                else FailureClassifier.classify(provider_outcome)
            )
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=failure,
                attempts=1,
                provider_calls=provider_calls_total,
                usage=None,
            )

        from structured_output_gateway.ports.provider import ProviderSuccess

        assert isinstance(provider_outcome, ProviderSuccess)

        logical_attempts = 1
        raw_prior = provider_outcome.text or (
            json.dumps(dict(provider_outcome.payload)) if provider_outcome.payload else ""
        )
        last_usage: Usage | None = provider_outcome.usage
        prev_signature: str | None = None

        try:
            result = run_pipeline(provider_outcome, definition, command.input)
            return GenerationResult(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                model=result.model,
                canonical_json=result.canonical_json,
                attempts=logical_attempts,
                provider_calls=provider_calls_total,
                usage=last_usage,
            )
        except Exception as exc:
            failure = FailureClassifier.classify(exc)
            issues: tuple[Any, ...] = getattr(exc, "issues", ()) or tuple(failure.issues)
            if not issues and failure.issues:
                issues = tuple(failure.issues)

            if failure.retry_domain.value not in ("validation_repair",):
                return GenerationFailure(
                    request_id=request_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    failure=failure,
                    attempts=logical_attempts,
                    provider_calls=provider_calls_total,
                    usage=last_usage,
                )

            failure_kind = _kind_for_failure(failure)
            payload_bytes, issue_codes = _signature_material(provider_outcome, failure, issues)
            signature = no_progress_signature(payload_bytes=payload_bytes, issue_codes=issue_codes)
            prev_signature = signature

            if RetryPolicy.decide(failure, budget, self._clock.now()).value != "validation_repair":
                return GenerationFailure(
                    request_id=request_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    failure=failure,
                    attempts=logical_attempts,
                    provider_calls=provider_calls_total,
                    usage=last_usage,
                )

            try:
                budget = budget.with_validation_repair()
            except ValueError:
                exhausted = Failure.from_code(
                    FailureCode.VALIDATION_RETRY_EXHAUSTED,
                    cause_code=failure.code,
                    issues=failure.issues,
                )
                return GenerationFailure(
                    request_id=request_id,
                    schema_name=command.schema_name,
                    schema_version=command.schema_version,
                    failure=exhausted,
                    attempts=logical_attempts,
                    provider_calls=provider_calls_total,
                    usage=last_usage,
                )

            for _ in range(2):
                if self._clock.now() >= deadline or budget.provider_calls_remaining == 0:
                    terminal = Failure.from_code(
                        FailureCode.DEADLINE_EXCEEDED
                        if self._clock.now() >= deadline
                        else FailureCode.PROVIDER_RETRY_EXHAUSTED,
                        cause_code=failure.code,
                        issues=failure.issues,
                    )
                    return GenerationFailure(
                        request_id=request_id,
                        schema_name=command.schema_name,
                        schema_version=command.schema_version,
                        failure=terminal,
                        attempts=logical_attempts,
                        provider_calls=provider_calls_total,
                        usage=last_usage,
                    )

                repair_prompt = PromptBuilder.repair(
                    definition,
                    command.input,
                    raw_prior,
                    kind=failure_kind,
                    issues=issues,
                    max_prior_bytes=self._repair_max_bytes,
                )
                messages = (
                    {"role": "system", "content": repair_prompt.system},
                    {"role": "user", "content": repair_prompt.user},
                )
                logical_attempts += 1
                provider_res2, provider_outcome2, provider_failure2, calls2 = _call_provider(
                    messages
                )
                provider_calls_total += calls2

                if isinstance(provider_outcome2, ProviderError):
                    failure2 = (
                        provider_failure2
                        if provider_failure2 is not None
                        else FailureClassifier.classify(provider_outcome2)
                    )
                    exhausted = Failure.from_code(
                        FailureCode.VALIDATION_RETRY_EXHAUSTED,
                        cause_code=failure2.code,
                        issues=failure2.issues,
                    )
                    return GenerationFailure(
                        request_id=request_id,
                        schema_name=command.schema_name,
                        schema_version=command.schema_version,
                        failure=exhausted,
                        attempts=logical_attempts,
                        provider_calls=provider_calls_total,
                        usage=None,
                    )

                assert isinstance(provider_outcome2, ProviderSuccess)
                raw_prior = provider_outcome2.text or (
                    json.dumps(dict(provider_outcome2.payload)) if provider_outcome2.payload else ""
                )
                last_usage = provider_outcome2.usage
                try:
                    result2 = run_pipeline(provider_outcome2, definition, command.input)
                    return GenerationResult(
                        request_id=request_id,
                        schema_name=command.schema_name,
                        schema_version=command.schema_version,
                        model=result2.model,
                        canonical_json=result2.canonical_json,
                        attempts=logical_attempts,
                        provider_calls=provider_calls_total,
                        usage=last_usage,
                    )
                except Exception as exc2:
                    failure2 = FailureClassifier.classify(exc2)
                    issues2: tuple[Any, ...] = getattr(exc2, "issues", ()) or tuple(failure2.issues)
                    if not issues2 and failure2.issues:
                        issues2 = tuple(failure2.issues)

                    if failure2.retry_domain.value != "validation_repair":
                        return GenerationFailure(
                            request_id=request_id,
                            schema_name=command.schema_name,
                            schema_version=command.schema_version,
                            failure=failure2,
                            attempts=logical_attempts,
                            provider_calls=provider_calls_total,
                            usage=last_usage,
                        )

                    payload_bytes2, issue_codes2 = _signature_material(
                        provider_outcome2, failure2, issues2
                    )
                    signature2 = no_progress_signature(
                        payload_bytes=payload_bytes2, issue_codes=issue_codes2
                    )
                    if signature2 == prev_signature:
                        exhausted = Failure.from_code(
                            FailureCode.VALIDATION_RETRY_EXHAUSTED,
                            cause_code=failure2.code,
                            issues=failure2.issues,
                        )
                        return GenerationFailure(
                            request_id=request_id,
                            schema_name=command.schema_name,
                            schema_version=command.schema_version,
                            failure=exhausted,
                            attempts=logical_attempts,
                            provider_calls=provider_calls_total,
                            usage=last_usage,
                        )
                    prev_signature = signature2

                    if (
                        RetryPolicy.decide(failure2, budget, self._clock.now()).value
                        != "validation_repair"
                    ):
                        return GenerationFailure(
                            request_id=request_id,
                            schema_name=command.schema_name,
                            schema_version=command.schema_version,
                            failure=failure2,
                            attempts=logical_attempts,
                            provider_calls=provider_calls_total,
                            usage=last_usage,
                        )

                    try:
                        budget = budget.with_validation_repair()
                    except ValueError:
                        exhausted = Failure.from_code(
                            FailureCode.VALIDATION_RETRY_EXHAUSTED,
                            cause_code=failure2.code,
                            issues=failure2.issues,
                        )
                        return GenerationFailure(
                            request_id=request_id,
                            schema_name=command.schema_name,
                            schema_version=command.schema_version,
                            failure=exhausted,
                            attempts=logical_attempts,
                            provider_calls=provider_calls_total,
                            usage=last_usage,
                        )

                    failure = failure2
                    issues = issues2
                    failure_kind = _kind_for_failure(failure2)
                    continue

            exhausted_final = Failure.from_code(
                FailureCode.VALIDATION_RETRY_EXHAUSTED,
                cause_code=failure.code,
                issues=failure.issues,
            )
            return GenerationFailure(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                failure=exhausted_final,
                attempts=logical_attempts,
                provider_calls=provider_calls_total,
                usage=last_usage,
            )


def _kind_for_failure(failure: Failure) -> Any:
    if failure.code == FailureCode.JSON_PARSE_ERROR:
        return FailureKind.parse
    if failure.code == FailureCode.SCHEMA_VALIDATION_ERROR:
        return FailureKind.schema
    return FailureKind.business


def _signature_material(
    provider_outcome: Any,
    failure: Failure,
    issues: tuple[Any, ...],
) -> tuple[bytes, tuple[str, ...]]:
    codes: tuple[str, ...]
    if issues:
        codes = tuple(sorted({str(getattr(i, "code", "")) for i in issues}))
    elif failure.issues:
        codes = tuple(sorted({str(getattr(i, "code", "")) for i in failure.issues}))
    else:
        codes = (failure.code.value,)

    payload_bytes: bytes
    if failure.code == FailureCode.JSON_PARSE_ERROR:
        raw = getattr(provider_outcome, "text", None) or ""
        if not isinstance(raw, str):
            raw = (
                str(provider_outcome.payload) if getattr(provider_outcome, "payload", None) else ""
            )
        payload_bytes = raw.encode("utf-8")
    else:
        raw_text = getattr(provider_outcome, "text", None)
        raw_payload = getattr(provider_outcome, "payload", None)
        if isinstance(raw_payload, dict):
            try:
                canonical = json.dumps(
                    dict(raw_payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False
                )
                payload_bytes = canonical.encode("utf-8")
            except (TypeError, ValueError):
                payload_bytes = (raw_text or "").encode("utf-8")
        elif isinstance(raw_text, str) and raw_text.strip():
            try:
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict):
                    payload_bytes = json.dumps(
                        parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                    ).encode("utf-8")
                else:
                    payload_bytes = raw_text.encode("utf-8")
            except (json.JSONDecodeError, ValueError):
                payload_bytes = raw_text.encode("utf-8")
        else:
            payload_bytes = (raw_text or "").encode("utf-8")

    return payload_bytes, codes
