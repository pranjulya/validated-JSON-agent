"""Core structured generation orchestrator implementing multi-layer validation and bounded repair."""

import hashlib
import json
import uuid
from typing import Any

from pydantic import ValidationError

from structured_output_gateway.application.parser import ResponseParser
from structured_output_gateway.application.prompt_builder import PromptBuilder
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.policies import NoProgressDetector, RetryBudget, RetryPolicy
from structured_output_gateway.domain.registry import SchemaRegistry
from structured_output_gateway.domain.types import (
    AttemptKind,
    GenerationCommand,
    GenerationMetadata,
    GenerationResult,
    RetryDisposition,
    SchemaKey,
    UsageMetrics,
    ValidationIssue,
)
from structured_output_gateway.ports.clock import ClockPort, SystemClock
from structured_output_gateway.ports.provider import (
    LLMProviderPort,
    ProviderRequest,
    ProviderResponse,
)
from structured_output_gateway.ports.repository import AttemptRecord, GenerationRepositoryPort
from structured_output_gateway.ports.telemetry import NoOpTelemetry, TelemetryPort

# Finish reasons that mean the provider cut the output off at the token cap.
# OpenAI-compatible adapters report this as "length". A truncated payload can
# still be syntactically valid JSON, so it must not be trusted as success.
_TRUNCATION_FINISH_REASONS = frozenset({"length"})


class StructuredGenerationService:
    """Coordinates generation, multi-layer validation, reason-aware repair, and durable audit."""

    def __init__(
        self,
        registry: SchemaRegistry,
        provider: LLMProviderPort,
        repository: GenerationRepositoryPort,
        clock: ClockPort | None = None,
        telemetry: TelemetryPort | None = None,
        deadline_seconds: float = 60.0,
        max_validation_repairs: int = 2,
        max_total_provider_calls: int = 5,
    ) -> None:
        self._registry = registry
        self._provider = provider
        self._repository = repository
        self._clock = clock or SystemClock()
        self._telemetry = telemetry or NoOpTelemetry()
        self._deadline_seconds = deadline_seconds
        self._max_validation_repairs = max_validation_repairs
        self._max_total_provider_calls = max_total_provider_calls

    def _record_issues(self, command: GenerationCommand, issues: list[ValidationIssue]) -> None:
        for issue in issues:
            self._telemetry.record_validation_failure_metric(
                command.schema_name, command.schema_version, issue.layer, issue.code
            )

    async def execute(self, command: GenerationCommand) -> GenerationResult:
        """Execute end-to-end structured generation workflow."""
        # 1. Resolve schema from registry
        schema_key = SchemaKey(name=command.schema_name, version=command.schema_version)
        schema_def = self._registry.resolve(schema_key)

        request_id = command.request_id or f"req_{uuid.uuid4().hex[:16]}"
        start_time = self._clock.monotonic()

        # 2. Compute input fingerprint
        input_fingerprint = hashlib.sha256(command.input_text.encode("utf-8")).hexdigest()

        # 3. Persist RECEIVED audit row (Fail closed if repository fails)
        try:
            await self._repository.record_request_received(command, input_fingerprint)
        except Exception as err:
            raise GatewayError(
                code=FailureCode.PERSISTENCE_ERROR,
                message="Failed to initialize request audit log. Generation aborted.",
            ) from err

        # 4. Initialize budgets and loop state
        budget = RetryBudget(
            start_time=start_time,
            deadline_seconds=self._deadline_seconds,
            max_validation_repairs=self._max_validation_repairs,
            max_total_provider_calls=self._max_total_provider_calls,
        )
        progress_detector = NoProgressDetector()

        total_input_tokens = 0
        total_output_tokens = 0
        logical_attempts = 0
        provider_calls = 0
        validation_retries = 0
        provider_retries = 0
        last_failure_code = FailureCode.INTERNAL_ERROR
        last_issues: list[ValidationIssue] = []

        prior_output_str = ""

        # 5. Logical generation & repair loop
        while True:
            if budget.is_deadline_exceeded:
                last_failure_code = FailureCode.DEADLINE_EXCEEDED
                break

            if not budget.can_make_provider_call():
                break

            logical_attempts += 1
            budget.record_logical_attempt()
            attempt_kind = (
                AttemptKind.INITIAL if logical_attempts == 1 else AttemptKind.VALIDATION_REPAIR
            )
            attempt_start = self._clock.now_utc()

            # Build messages (initial or repair)
            if logical_attempts == 1:
                messages = PromptBuilder.build_initial_prompt(schema_def, command.input_text)
            else:
                messages = PromptBuilder.build_repair_prompt(
                    schema_def=schema_def,
                    source_text=command.input_text,
                    prior_output=prior_output_str,
                    issues=last_issues,
                    attempt_number=logical_attempts,
                )

            provider_req = ProviderRequest(
                messages=messages,
                provider_safe_schema=schema_def.provider_schema,
                model_alias=command.model_alias,
                temperature=0.0,
                max_tokens=schema_def.max_output_tokens,
                timeout_seconds=budget.remaining_seconds,
                correlation_id=command.correlation_id,
            )

            # Execute provider call
            provider_calls += 1
            budget.record_provider_call()
            provider_resp: ProviderResponse = await self._provider.generate(provider_req)
            self._telemetry.record_provider_call_metric(
                command.provider_alias,
                command.model_alias,
                "success" if provider_resp.success else str(provider_resp.failure_code),
                provider_resp.usage.latency_ms,
            )

            if provider_resp.usage.input_tokens:
                total_input_tokens += provider_resp.usage.input_tokens
            if provider_resp.usage.output_tokens:
                total_output_tokens += provider_resp.usage.output_tokens

            # Handle Provider-level error / refusal
            if not provider_resp.success:
                last_failure_code = provider_resp.failure_code or FailureCode.PROVIDER_UNAVAILABLE
                attempt_record = AttemptRecord(
                    request_id=request_id,
                    logical_attempt_number=logical_attempts,
                    provider_call_number=provider_calls,
                    attempt_kind=attempt_kind,
                    provider_request_id=provider_resp.provider_request_id,
                    finish_reason=provider_resp.finish_reason,
                    failure_code=last_failure_code,
                    retry_disposition=RetryDisposition.STOP,
                    usage=provider_resp.usage,
                    started_at=attempt_start,
                    completed_at=self._clock.now_utc(),
                )
                await self._repository.record_attempt(attempt_record)
                break

            prior_output_str = provider_resp.raw_text or (
                json.dumps(provider_resp.parsed_json) if provider_resp.parsed_json else ""
            )

            # Step A: Strict JSON Parsing.
            # A token-cap stop is a failure even when the text parses: the model
            # may have closed the object early. Repair it like other parse defects.
            parsed_data: dict[str, Any] | None = None
            parse_issues: list[ValidationIssue] = []
            finish_reason = (provider_resp.finish_reason or "").strip().lower()
            if finish_reason in _TRUNCATION_FINISH_REASONS:
                parse_issues = [
                    ValidationIssue(
                        code="TRUNCATED_OUTPUT",
                        message=(
                            "Provider output hit the token limit and was truncated. "
                            "Emit one complete JSON object."
                        ),
                        repairable=True,
                        layer="PARSE",
                    )
                ]
                last_failure_code = FailureCode.JSON_PARSE_ERROR
            else:
                try:
                    parsed_data = ResponseParser.parse(
                        raw_text=provider_resp.raw_text,
                        pre_parsed=provider_resp.parsed_json,
                    )
                except GatewayError as err:
                    parse_issues = err.details
                    last_failure_code = FailureCode.JSON_PARSE_ERROR
                except Exception:
                    # Parse bugs must not leave the audit row RECEIVED.
                    last_failure_code = FailureCode.INTERNAL_ERROR
                    last_issues = []
                    break

            if parse_issues:
                last_issues = parse_issues
                self._record_issues(command, last_issues)
                progress_ok = progress_detector.check_and_record(
                    None, prior_output_str, last_issues
                )
                disposition = RetryPolicy.decide(
                    FailureCode.JSON_PARSE_ERROR, budget, last_issues, progress_ok
                )

                attempt_record = AttemptRecord(
                    request_id=request_id,
                    logical_attempt_number=logical_attempts,
                    provider_call_number=provider_calls,
                    attempt_kind=attempt_kind,
                    provider_request_id=provider_resp.provider_request_id,
                    finish_reason=provider_resp.finish_reason,
                    failure_code=FailureCode.JSON_PARSE_ERROR,
                    retry_disposition=disposition,
                    usage=provider_resp.usage,
                    issues=last_issues,
                    started_at=attempt_start,
                    completed_at=self._clock.now_utc(),
                )
                await self._repository.record_attempt(attempt_record)

                if disposition == RetryDisposition.VALIDATION_REPAIR:
                    validation_retries += 1
                    budget.record_validation_repair()
                    continue
                break

            assert parsed_data is not None

            # Step B: Strict Pydantic Validation
            schema_issues: list[ValidationIssue] = []
            validated_model = None
            try:
                validated_model = schema_def.model_cls.model_validate(parsed_data)
            except ValidationError as err:
                last_failure_code = FailureCode.SCHEMA_VALIDATION_ERROR
                for error_item in err.errors():
                    loc_str = ".".join(str(elem) for elem in error_item["loc"])
                    schema_issues.append(
                        ValidationIssue(
                            code="SCHEMA_CONSTRAINT_VIOLATION",
                            path=loc_str,
                            message=error_item["msg"],
                            repairable=True,
                            layer="SCHEMA",
                        )
                    )
            except Exception:
                last_failure_code = FailureCode.INTERNAL_ERROR
                last_issues = []
                break

            if schema_issues:
                last_issues = schema_issues
                self._record_issues(command, last_issues)
                progress_ok = progress_detector.check_and_record(
                    parsed_data, prior_output_str, last_issues
                )
                disposition = RetryPolicy.decide(
                    FailureCode.SCHEMA_VALIDATION_ERROR, budget, last_issues, progress_ok
                )

                attempt_record = AttemptRecord(
                    request_id=request_id,
                    logical_attempt_number=logical_attempts,
                    provider_call_number=provider_calls,
                    attempt_kind=attempt_kind,
                    provider_request_id=provider_resp.provider_request_id,
                    finish_reason=provider_resp.finish_reason,
                    failure_code=FailureCode.SCHEMA_VALIDATION_ERROR,
                    retry_disposition=disposition,
                    usage=provider_resp.usage,
                    issues=last_issues,
                    started_at=attempt_start,
                    completed_at=self._clock.now_utc(),
                )
                await self._repository.record_attempt(attempt_record)

                if disposition == RetryDisposition.VALIDATION_REPAIR:
                    validation_retries += 1
                    budget.record_validation_repair()
                    continue
                break

            assert validated_model is not None

            # Step C: Mechanical Business Validation
            try:
                business_issues = schema_def.business_validator.validate(
                    validated_model, command.input_text
                )
            except Exception:
                last_failure_code = FailureCode.INTERNAL_ERROR
                last_issues = []
                break
            if business_issues:
                last_issues = business_issues
                self._record_issues(command, last_issues)
                last_failure_code = FailureCode.BUSINESS_VALIDATION_ERROR
                progress_ok = progress_detector.check_and_record(
                    parsed_data, prior_output_str, last_issues
                )
                disposition = RetryPolicy.decide(
                    FailureCode.BUSINESS_VALIDATION_ERROR, budget, last_issues, progress_ok
                )

                attempt_record = AttemptRecord(
                    request_id=request_id,
                    logical_attempt_number=logical_attempts,
                    provider_call_number=provider_calls,
                    attempt_kind=attempt_kind,
                    provider_request_id=provider_resp.provider_request_id,
                    finish_reason=provider_resp.finish_reason,
                    failure_code=FailureCode.BUSINESS_VALIDATION_ERROR,
                    retry_disposition=disposition,
                    usage=provider_resp.usage,
                    issues=last_issues,
                    started_at=attempt_start,
                    completed_at=self._clock.now_utc(),
                )
                await self._repository.record_attempt(attempt_record)

                if disposition == RetryDisposition.VALIDATION_REPAIR:
                    validation_retries += 1
                    budget.record_validation_repair()
                    continue
                break

            # SUCCESS PATH: Multi-layer validation passed!
            attempt_record = AttemptRecord(
                request_id=request_id,
                logical_attempt_number=logical_attempts,
                provider_call_number=provider_calls,
                attempt_kind=attempt_kind,
                provider_request_id=provider_resp.provider_request_id,
                finish_reason=provider_resp.finish_reason,
                failure_code=None,
                retry_disposition=RetryDisposition.NONE,
                usage=provider_resp.usage,
                started_at=attempt_start,
                completed_at=self._clock.now_utc(),
            )
            await self._repository.record_attempt(attempt_record)

            final_metadata = GenerationMetadata(
                logical_attempts=logical_attempts,
                provider_calls=provider_calls,
                validation_retries=validation_retries,
                provider_retries=provider_retries,
                repaired=(validation_retries > 0),
            )
            final_usage = UsageMetrics(
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                latency_ms=(self._clock.monotonic() - start_time) * 1000.0,
            )

            # Persist terminal success with bounded retries (fail closed on failure)
            commit_succeeded = False
            for _ in range(3):
                try:
                    await self._repository.complete_success(request_id, final_metadata, final_usage)
                    commit_succeeded = True
                    break
                except Exception:
                    continue

            if not commit_succeeded:
                raise GatewayError(
                    code=FailureCode.PERSISTENCE_ERROR,
                    message="Failed to persist generation success record to audit database.",
                )

            self._telemetry.record_request_metric(
                command.schema_name,
                command.schema_version,
                "success",
                final_usage.latency_ms,
            )
            if validation_retries:
                self._telemetry.record_repair_metric(
                    command.schema_name, command.schema_version, "repaired"
                )

            # Return canonical serialization from validated Pydantic model
            return GenerationResult(
                request_id=request_id,
                schema_name=command.schema_name,
                schema_version=command.schema_version,
                data=validated_model.model_dump(mode="json"),
                metadata=final_metadata,
                usage=final_usage,
            )

        # TERMINAL FAILURE PATH
        final_metadata = GenerationMetadata(
            logical_attempts=logical_attempts,
            provider_calls=provider_calls,
            validation_retries=validation_retries,
            provider_retries=provider_retries,
            repaired=False,
        )
        final_usage = UsageMetrics(
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            latency_ms=(self._clock.monotonic() - start_time) * 1000.0,
        )

        terminal_code = (
            FailureCode.VALIDATION_RETRY_EXHAUSTED
            if last_failure_code
            in (
                FailureCode.JSON_PARSE_ERROR,
                FailureCode.SCHEMA_VALIDATION_ERROR,
                FailureCode.BUSINESS_VALIDATION_ERROR,
            )
            else last_failure_code
        )

        self._telemetry.record_request_metric(
            command.schema_name, command.schema_version, "failure", final_usage.latency_ms
        )
        if validation_retries:
            self._telemetry.record_repair_metric(
                command.schema_name, command.schema_version, "exhausted"
            )

        try:
            await self._repository.complete_failure(
                request_id, terminal_code, final_metadata, final_usage
            )
        except Exception:
            pass

        raise GatewayError(
            code=terminal_code,
            details=last_issues,
            retryable=False,
        )
