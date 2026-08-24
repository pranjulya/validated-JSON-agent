from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.application.structured_generation import (
    GenerationFailure,
    GenerationResult,
    StructuredGenerationService,
)
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.policies import RetryBudget
from structured_output_gateway.domain.registry import Lifecycle, RegistryBuilder
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validators.customer_profile_v1 import (
    CustomerProfileV1Validator,
)
from structured_output_gateway.infrastructure.providers.resilience import ResilientLLMProvider
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
    ProviderSuccess,
    ResilientOutcome,
    ResilientProvider,
    Usage,
)
from structured_output_gateway.ports.time import CancellationToken, Clock, IdFactory

FIXTURES = Path("tests/fixtures/examples")


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


class _FakeClock(Clock):
    def __init__(self, now: datetime | None = None) -> None:
        self._now = now or datetime(2026, 8, 24, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now


class _FakeIds(IdFactory):
    def request_id(self) -> str:
        return "req_0123456789abcdef0123456789abcdef"


class _CountingProvider(LLMProvider):
    def __init__(self, *outcomes: ProviderSuccess | ProviderError) -> None:
        self.calls: list[ProviderRequest] = []
        self.outcomes = list(outcomes)

    def generate(self, request: ProviderRequest) -> ProviderSuccess | ProviderError:
        self.calls.append(request)
        return self.outcomes.pop(0)


class _CapturingResilientProvider(ResilientProvider):
    def __init__(self, outcome: ResilientOutcome) -> None:
        self.outcome = outcome
        self.calls: list[tuple[ProviderRequest, RetryBudget]] = []

    def generate(
        self,
        request: ProviderRequest,
        budget: RetryBudget,
        cancelled: CancellationToken | None = None,
    ) -> ResilientOutcome:
        del cancelled
        self.calls.append((request, budget))
        return self.outcome


class _NoSleep:
    def sleep(self, seconds: float) -> None:
        assert seconds == 0.0


class _MinimumRandom:
    def uniform(self, minimum: float, maximum: float) -> float:
        del maximum
        return minimum


def _success(payload: dict | None, *, text: str | None = None) -> ProviderSuccess:
    return ProviderSuccess(
        payload=payload,
        text=text if text is not None else (json.dumps(payload) if payload is not None else None),
        usage=Usage(input_tokens=10, output_tokens=20),
        provider_request_id="pr_1",
        finish_reason="stop",
        refused=False,
    )


def _service_for(provider: LLMProvider, registry=None) -> StructuredGenerationService:
    if registry is None:
        from structured_output_gateway.domain.registry import build_default_registry

        registry = build_default_registry()
    return StructuredGenerationService(
        registry=registry,
        provider=provider,
        clock=_FakeClock(),
        id_factory=_FakeIds(),
    )


def _service_for_resilient(
    provider: ResilientProvider, registry=None
) -> StructuredGenerationService:
    if registry is None:
        from structured_output_gateway.domain.registry import build_default_registry

        registry = build_default_registry()
    return StructuredGenerationService(
        registry=registry,
        resilient_provider=provider,
        clock=_FakeClock(),
        id_factory=_FakeIds(),
    )


def _command(schema_name: str, schema_version: str, input_text: str) -> GenerationCommand:
    return GenerationCommand(
        schema_name=schema_name, schema_version=schema_version, input=input_text
    )


def test_happy_path_customer_profile() -> None:
    payload = _load(FIXTURES / "customer_profile" / "valid-spec.json")
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    result = service.generate(_command("customer_profile", "1", "John Smith …"))
    assert isinstance(result, GenerationResult)
    assert result.request_id.startswith("req_")
    assert result.schema_name == "customer_profile"
    assert result.schema_version == "1"
    assert isinstance(result.model, CustomerProfileV1)
    assert isinstance(result.model, CanonicalModel)
    assert json.loads(result.canonical_json) == payload
    assert result.attempts == 1
    assert result.logical_attempts == 1
    assert result.provider_calls == 1
    assert result.provider_retries == 0
    assert result.validation_retries == 0
    assert result.repaired is False
    assert result.usage is not None
    assert len(provider.calls) == 1


def test_happy_path_invoice_extraction() -> None:
    payload = _load(FIXTURES / "invoice_extraction" / "valid-spec.json")
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    result = service.generate(_command("invoice_extraction", "1", "invoice text"))
    assert isinstance(result, GenerationResult)
    assert isinstance(result.model, InvoiceExtractionV1)
    assert json.loads(result.canonical_json) == payload
    assert result.attempts == 1 and result.provider_calls == 1
    assert result.provider_retries == result.validation_retries == 0
    assert result.repaired is False


def test_happy_path_support_ticket() -> None:
    payload = _load(FIXTURES / "support_ticket" / "valid-spec.json")
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    result = service.generate(_command("support_ticket", "1", "ticket text"))
    assert isinstance(result, GenerationResult)
    assert isinstance(result.model, SupportTicketV1)
    assert json.loads(result.canonical_json) == payload
    assert result.attempts == result.logical_attempts == 1
    assert result.provider_calls == 1
    assert result.provider_retries == result.validation_retries == 0
    assert result.repaired is False


def test_unknown_schema_early_failure_zero_calls() -> None:
    provider = _CountingProvider(_success({"name": "A", "email": "a@b.co"}))
    service = _service_for(provider)
    outcome = service.generate(_command("unknown", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.SCHEMA_NOT_FOUND
    assert outcome.attempts == 1 and outcome.provider_calls == 0
    assert len(provider.calls) == 0


def test_unknown_version_early_failure() -> None:
    provider = _CountingProvider(_success({"name": "A", "email": "a@b.co"}))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "999", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.SCHEMA_NOT_FOUND
    assert len(provider.calls) == 0


def test_disabled_schema_early_failure() -> None:
    class _Probe(CanonicalModel):
        """Probe."""

        x: str

    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="1",
        model_type=_Probe,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    provider = _CountingProvider(_success({"x": "a"}))
    service = _service_for(provider, registry=registry)
    outcome = service.generate(_command("probe", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.SCHEMA_VERSION_DISABLED
    assert len(provider.calls) == 0


def test_provider_error_is_classified() -> None:
    provider = _CountingProvider(ProviderError(ProviderErrorKind.rate_limit, detail="http_429"))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.PROVIDER_RATE_LIMIT
    assert outcome.attempts == 1 and outcome.provider_calls == 1
    assert outcome.logical_attempts == 1
    assert outcome.provider_retries == outcome.validation_retries == 0
    assert outcome.repaired is False
    assert outcome.usage is None


def test_parse_failure_is_classified() -> None:
    provider = _CountingProvider(_success(None, text="not json at all {{{"))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.JSON_PARSE_ERROR


def test_schema_failure_is_classified() -> None:
    payload = {"name": "A", "email": "a@b.co", "age": "35"}  # age is string, schema rejects
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.SCHEMA_VALIDATION_ERROR


def test_schema_failure_has_extra_field_issue() -> None:
    payload = {"name": "A", "email": "a@b.co", "extra": True}
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.SCHEMA_VALIDATION_ERROR
    assert any("extra" in issue.code or "extra" in issue.path for issue in outcome.failure.issues)


def test_business_failure_invoice_total_mismatch() -> None:
    payload = _load(FIXTURES / "invoice_extraction" / "valid-spec.json")
    payload = dict(payload)
    payload["total"] = "999.99"
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    outcome = service.generate(_command("invoice_extraction", "1", "invoice text"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.BUSINESS_VALIDATION_ERROR
    assert any(issue.path == "total" for issue in outcome.failure.issues)


def test_business_failure_security_low() -> None:
    payload = {
        "title": "Possible breach",
        "category": "security",
        "priority": "low",
        "description": "User reports a suspicious login email that might be phishing.",
    }
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    outcome = service.generate(_command("support_ticket", "1", "ticket text"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.BUSINESS_VALIDATION_ERROR
    assert any(issue.code == "SECURITY_TICKET_PRIORITY_TOO_LOW" for issue in outcome.failure.issues)


def test_request_id_prefix_on_failure() -> None:
    provider = _CountingProvider(ProviderError(ProviderErrorKind.timeout, detail="deadline"))
    service = _service_for(provider)
    outcome = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(outcome, GenerationFailure)
    assert outcome.request_id.startswith("req_")


def test_single_call_guarantee_and_budget_allocated() -> None:
    payload = _load(FIXTURES / "customer_profile" / "valid-spec.json")
    provider = _CountingProvider(_success(payload))
    service = _service_for(provider)
    result = service.generate(_command("customer_profile", "1", "hi"))
    assert isinstance(result, GenerationResult)
    assert len(provider.calls) == 1
    assert provider.calls[0].deadline.tzinfo is not None
    assert provider.calls[0].schema_name == "customer_profile_v1"


def test_allocated_retry_budget_is_passed_to_resilient_provider() -> None:
    payload = _load(FIXTURES / "customer_profile" / "valid-spec.json")
    success = _success(payload)
    provider = _CapturingResilientProvider(
        ResilientOutcome(success, provider_calls=1, provider_retries=0)
    )
    service = _service_for_resilient(provider)

    result = service.generate(_command("customer_profile", "1", "hi"))

    assert isinstance(result, GenerationResult)
    assert len(provider.calls) == 1
    request, budget = provider.calls[0]
    assert budget.deadline == request.deadline
    assert budget.provider_calls_remaining == 5
    assert budget.provider_retries_remaining == 2


def test_timeout_then_success_keeps_one_logical_attempt_and_reports_inner_calls() -> None:
    payload = _load(FIXTURES / "customer_profile" / "valid-spec.json")
    inner = _CountingProvider(ProviderError(ProviderErrorKind.timeout), _success(payload))
    provider = ResilientLLMProvider(
        inner,
        clock=_FakeClock(),
        sleeper=_NoSleep(),
        random=_MinimumRandom(),
    )
    service = _service_for_resilient(provider)

    result = service.generate(_command("customer_profile", "1", "hi"))

    assert isinstance(result, GenerationResult)
    assert result.attempts == result.logical_attempts == 1
    assert result.provider_calls == 2
    assert result.provider_retries == 1
    assert result.validation_retries == 0
    assert result.repaired is False
    assert len(inner.calls) == 2


def test_provider_retry_exhaustion_preserves_terminal_failure_and_cause() -> None:
    inner = _CountingProvider(
        ProviderError(ProviderErrorKind.timeout),
        ProviderError(ProviderErrorKind.timeout),
        ProviderError(ProviderErrorKind.timeout),
    )
    provider = ResilientLLMProvider(
        inner,
        clock=_FakeClock(),
        sleeper=_NoSleep(),
        random=_MinimumRandom(),
    )
    service = _service_for_resilient(provider)

    outcome = service.generate(_command("customer_profile", "1", "hi"))

    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is FailureCode.PROVIDER_RETRY_EXHAUSTED
    assert outcome.failure.cause_code is FailureCode.PROVIDER_TIMEOUT
    assert outcome.attempts == outcome.logical_attempts == 1
    assert outcome.provider_calls == 3
    assert outcome.provider_retries == 2
    assert outcome.validation_retries == 0
    assert outcome.repaired is False
    assert len(inner.calls) == 3


@pytest.mark.parametrize(
    ("command", "success", "failure_code"),
    [
        (
            _command("customer_profile", "1", "hi"),
            _success(None, text="not json at all {{{"),
            FailureCode.JSON_PARSE_ERROR,
        ),
        (
            _command("customer_profile", "1", "hi"),
            _success({"name": "A", "email": "a@b.co", "age": "35"}),
            FailureCode.SCHEMA_VALIDATION_ERROR,
        ),
        (
            _command("support_ticket", "1", "ticket text"),
            _success(
                {
                    "title": "Possible breach",
                    "category": "security",
                    "priority": "low",
                    "description": (
                        "User reports a suspicious login email that might be phishing."
                    ),
                }
            ),
            FailureCode.BUSINESS_VALIDATION_ERROR,
        ),
    ],
)
def test_invalid_success_payload_is_not_retried_by_resilience(
    command: GenerationCommand,
    success: ProviderSuccess,
    failure_code: FailureCode,
) -> None:
    inner = _CountingProvider(success)
    provider = ResilientLLMProvider(
        inner,
        clock=_FakeClock(),
        sleeper=_NoSleep(),
        random=_MinimumRandom(),
    )
    service = _service_for_resilient(provider)

    outcome = service.generate(command)

    assert isinstance(outcome, GenerationFailure)
    assert outcome.failure.code is failure_code
    assert outcome.provider_calls == 1
    assert outcome.provider_retries == 0
    assert outcome.validation_retries == 0
    assert outcome.repaired is False
    assert len(inner.calls) == 1
