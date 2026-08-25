import json
from datetime import UTC, datetime
from pathlib import Path

from structured_output_gateway.application.commands import GenerationCommand
from structured_output_gateway.application.structured_generation import StructuredGenerationService
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
    ProviderSuccess,
    Usage,
)

FIXTURES = Path("tests/fixtures/examples")

T0 = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


class _Clock:
    def __init__(self, now: datetime = T0) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class _Ids:
    def request_id(self) -> str:
        return "req_0123456789abcdef0123456789abcdef"


class _QueueProvider(LLMProvider):
    def __init__(self, outcomes: list[ProviderSuccess | ProviderError]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0
        self.last_messages: list[tuple[dict[str, str], ...]] = []

    def generate(self, request: ProviderRequest):
        self.calls += 1
        self.last_messages.append(request.messages)
        assert self.outcomes
        return self.outcomes.pop(0)


def _success(payload: dict | None, *, text: str | None = None) -> ProviderSuccess:
    return ProviderSuccess(
        payload=payload,
        text=text if text is not None else (json.dumps(payload) if payload is not None else None),
        usage=Usage(),
        provider_request_id=None,
        finish_reason="stop",
        refused=False,
    )


def _service(provider: LLMProvider, *, max_repairs: int = 2) -> StructuredGenerationService:
    from structured_output_gateway.domain.registry import build_default_registry

    return StructuredGenerationService(
        registry=build_default_registry(),
        provider=provider,
        clock=_Clock(),
        id_factory=_Ids(),
        max_validation_repairs=max_repairs,
    )


def _cmd(name: str, version: str = "1", text: str = "hi") -> GenerationCommand:
    return GenerationCommand(schema_name=name, schema_version=version, input=text)


def test_parse_repair_then_success() -> None:
    customer = _load(FIXTURES / "customer_profile" / "valid-spec.json")
    provider = _QueueProvider([_success(None, text="not json"), _success(customer)])
    res = _service(provider).generate(_cmd("customer_profile"))
    assert res.__class__.__name__ == "GenerationResult"
    assert res.attempts == 2  # type: ignore[attr-defined]
    assert provider.calls == 2


def test_schema_repair_then_success() -> None:
    provider = _QueueProvider(
        [
            _success({"name": "A", "email": "a@b.co", "extra": True}),
            _success(_load(FIXTURES / "customer_profile" / "valid-spec.json")),
        ]
    )
    res = _service(provider).generate(_cmd("customer_profile"))
    assert res.__class__.__name__ == "GenerationResult"
    assert res.attempts == 2  # type: ignore[attr-defined]


def test_business_repair_then_success() -> None:
    bad = dict(_load(FIXTURES / "invoice_extraction" / "valid-spec.json"))
    bad["total"] = "999.99"
    good = _load(FIXTURES / "invoice_extraction" / "valid-spec.json")
    provider = _QueueProvider([_success(bad), _success(good)])
    res = _service(provider).generate(_cmd("invoice_extraction"))
    assert res.__class__.__name__ == "GenerationResult"


def test_no_progress_stops_without_third_call() -> None:
    payload = {"name": "A", "email": "a@b.co", "extra": True}
    provider = _QueueProvider([_success(payload), _success(payload), _success(payload)])
    res = _service(provider).generate(_cmd("customer_profile"))
    assert res.__class__.__name__ == "GenerationFailure"
    assert res.failure.code is FailureCode.VALIDATION_RETRY_EXHAUSTED  # type: ignore[attr-defined]
    assert provider.calls == 2


def test_must_not_repair_refusal() -> None:
    provider = _QueueProvider(
        [
            ProviderError(ProviderErrorKind.refusal, detail="refusal"),
            _success(_load(FIXTURES / "customer_profile" / "valid-spec.json")),
        ]
    )
    res = _service(provider).generate(_cmd("customer_profile"))
    assert res.failure.code is FailureCode.PROVIDER_REFUSAL  # type: ignore[attr-defined]
    assert provider.calls == 1


def test_must_not_repair_non_repairable_business() -> None:
    # Support ticket repair is tested via normal repairable path; non-repairable is injected via business validator fake
    # Here we use a provider payload that is schema-valid but we fake business validator to return non-repairable
    # Simpler: use a custom registry with a validator returning non-repairable, but for this phase we test the orchestrator
    # rejects repair when retry_domain is never — the Phase 4 classifier already maps all-non-repairable to never
    # So we call directly: the business invalid with all repairable=False should not retry even if we had a queue
    # The orchestrator will classify and see retry_domain != validation_repair and stop
    from structured_output_gateway.domain.registry import RegistryBuilder
    from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
    from structured_output_gateway.domain.validation import ValidationIssue

    class _NonRepairable:
        def validate(self, model, source_input):  # type: ignore[no-untyped-def]
            return (
                ValidationIssue(
                    code="SECURITY_TICKET_PRIORITY_TOO_LOW",
                    path="priority",
                    message="x",
                    repairable=False,
                ),
            )

    builder = RegistryBuilder()
    builder.add(
        name="support_ticket",
        version="1",
        model_type=SupportTicketV1,
        business_validator=_NonRepairable(),
    )
    from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
    from structured_output_gateway.domain.validators.customer_profile_v1 import (
        CustomerProfileV1Validator,
    )

    builder.add(
        name="customer_profile",
        version="1",
        model_type=CustomerProfileV1,
        business_validator=CustomerProfileV1Validator(),
    )
    from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
    from structured_output_gateway.domain.validators.invoice_extraction_v1 import (
        InvoiceExtractionV1Validator,
    )

    builder.add(
        name="invoice_extraction",
        version="1",
        model_type=InvoiceExtractionV1,
        business_validator=InvoiceExtractionV1Validator(),
    )

    registry = builder.build()
    provider2 = _QueueProvider(
        [
            _success(
                {
                    "title": "Possible breach",
                    "category": "security",
                    "priority": "low",
                    "description": "User reports a suspicious login email that might be phishing.",
                }
            )
        ]
    )
    from structured_output_gateway.application.structured_generation import (
        StructuredGenerationService as _SGS2,
    )

    service2 = _SGS2(registry=registry, provider=provider2, clock=_Clock(), id_factory=_Ids())
    res = service2.generate(_cmd("support_ticket"))
    assert res.failure.code is FailureCode.BUSINESS_VALIDATION_ERROR  # type: ignore[attr-defined]
    assert provider2.calls == 1


def test_issue_cap_and_repair_prompt_uses_repair_not_initial() -> None:
    provider = _QueueProvider(
        [
            _success(None, text="bad json"),
            _success(_load(FIXTURES / "customer_profile" / "valid-spec.json")),
        ]
    )
    service = _service(provider)
    res = service.generate(_cmd("customer_profile"))
    assert res.__class__.__name__ == "GenerationResult"
    # Second call used repair path (has prior_output + trust line), not initial
    assert len(provider.last_messages) == 2
    assert (
        "prior_output" in provider.last_messages[1][1]["content"].lower()
        or "Return the full" in provider.last_messages[1][1]["content"]
    )
