"""Integration tests for StructuredGenerationService verifying end-to-end multi-layer validation."""

import pytest

from structured_output_gateway.application.orchestrator import StructuredGenerationService
from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import create_default_registry
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.types import GenerationCommand, ValidationIssue
from structured_output_gateway.domain.validators.invoice_extraction_v1 import (
    InvoiceExtractionBusinessValidatorV1,
)
from structured_output_gateway.infrastructure.persistence.repository import (
    InMemoryGenerationRepository,
)
from structured_output_gateway.infrastructure.providers.mock_provider import MockProvider
from structured_output_gateway.ports.provider import ProviderResponse


@pytest.mark.asyncio
async def test_successful_first_attempt_generation() -> None:
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            ProviderResponse(
                success=True,
                raw_text='{"name": "Sarah Connor", "email": "sarah@resistance.org", "age": 29}',
            )
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="Sarah Connor, age 29, email sarah@resistance.org",
        request_id="req_test_001",
    )

    result = await service.execute(command)

    assert result.status == "success" if hasattr(result, "status") else True
    assert result.data["name"] == "Sarah Connor"
    assert result.data["email"] == "sarah@resistance.org"
    assert result.data["age"] == 29
    assert result.metadata.logical_attempts == 1
    assert result.metadata.repaired is False
    assert repo.requests["req_test_001"]["status"] == "SUCCEEDED"


@pytest.mark.asyncio
async def test_malformed_json_repair_success() -> None:
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            # 1st attempt: malformed JSON
            ProviderResponse(success=True, raw_text='{"name": "Sarah", "age": }'),
            # 2nd attempt: corrected valid JSON
            ProviderResponse(
                success=True,
                raw_text='{"name": "Sarah Connor", "email": "sarah@resistance.org", "age": 29}',
            ),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="Sarah Connor, age 29, email sarah@resistance.org",
        request_id="req_test_002",
    )

    result = await service.execute(command)

    assert result.data["name"] == "Sarah Connor"
    assert result.metadata.logical_attempts == 2
    assert result.metadata.validation_retries == 1
    assert result.metadata.repaired is True


@pytest.mark.asyncio
async def test_invoice_arithmetic_business_repair_success() -> None:
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            # 1st attempt: Total does not match subtotal + tax
            ProviderResponse(
                success=True,
                raw_text=(
                    '{"invoice_number": "INV-101", "invoice_date": "2026-08-20", "currency": "USD",'
                    ' "line_items": [{"description": "Server", "quantity": "1", "unit_price": "100.00", "line_total": "100.00"}],'
                    ' "subtotal": "100.00", "tax": "10.00", "total": "999.00"}'
                ),
            ),
            # 2nd attempt: Self-repaired correct total
            ProviderResponse(
                success=True,
                raw_text=(
                    '{"invoice_number": "INV-101", "invoice_date": "2026-08-20", "currency": "USD",'
                    ' "line_items": [{"description": "Server", "quantity": "1", "unit_price": "100.00", "line_total": "100.00"}],'
                    ' "subtotal": "100.00", "tax": "10.00", "total": "110.00"}'
                ),
            ),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="invoice_extraction",
        schema_version="1",
        input_text="Invoice INV-101 on 2026-08-20. Server 1x 100.00 = 100.00. Tax 10.00, Total 110.00",
        request_id="req_test_003",
    )

    result = await service.execute(command)

    assert result.data["total"] == "110.00"
    assert result.metadata.logical_attempts == 2
    assert result.metadata.repaired is True


@pytest.mark.asyncio
async def test_repeated_failure_halts_on_no_progress() -> None:
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            # 1st attempt: invalid email
            ProviderResponse(
                success=True,
                raw_text='{"name": "Alice", "email": "not-valid-email", "age": 25}',
            ),
            # 2nd attempt: identical invalid output
            ProviderResponse(
                success=True,
                raw_text='{"name": "Alice", "email": "not-valid-email", "age": 25}',
            ),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="Alice, invalid email",
        request_id="req_test_004",
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.VALIDATION_RETRY_EXHAUSTED
    assert len(mock_provider.recorded_requests) == 2  # Stopped early without infinite attempts


@pytest.mark.asyncio
async def test_configured_request_deadline_prevents_provider_call() -> None:
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider()
    service = StructuredGenerationService(
        registry=registry,
        provider=mock_provider,
        repository=repo,
        deadline_seconds=0.0,
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="No provider call should be attempted.",
        request_id="req_test_deadline",
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.DEADLINE_EXCEEDED
    assert mock_provider.recorded_requests == []


@pytest.mark.asyncio
async def test_finish_reason_length_is_not_accepted_as_success() -> None:
    """Token-capped output is not trusted, even when the JSON is schema-valid."""
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    truncated = ProviderResponse(
        success=True,
        raw_text='{"name":"Ann","email":"a@b.co","age":30}',
        finish_reason="length",
    )
    # Repeat the truncation so a repair loop cannot fall through to the mock default.
    mock_provider = MockProvider(responses=[truncated, truncated, truncated])
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="Ann, age 30, email a@b.co",
        request_id="req_test_length",
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.VALIDATION_RETRY_EXHAUSTED
    assert any(issue.code == "TRUNCATED_OUTPUT" for issue in exc_info.value.details)
    assert repo.requests["req_test_length"]["status"] == "FAILED"
    assert len(mock_provider.recorded_requests) >= 2
    assert all(attempt.finish_reason == "length" for attempt in repo.attempts)
    assert all(attempt.failure_code == FailureCode.JSON_PARSE_ERROR for attempt in repo.attempts)


@pytest.mark.asyncio
async def test_finish_reason_length_retries_then_accepts_complete_output() -> None:
    """A later complete response can succeed after a truncated attempt is rejected."""
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            ProviderResponse(
                success=True,
                raw_text='{"name":"Ann","email":"a@b.co","age":30}',
                finish_reason="length",
            ),
            ProviderResponse(
                success=True,
                raw_text='{"name": "Sarah Connor", "email": "sarah@resistance.org", "age": 29}',
                finish_reason="stop",
            ),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="Sarah Connor, age 29, email sarah@resistance.org",
        request_id="req_test_length_repair",
    )

    result = await service.execute(command)

    assert result.data["name"] == "Sarah Connor"
    assert result.data["email"] == "sarah@resistance.org"
    assert result.metadata.logical_attempts == 2
    assert result.metadata.repaired is True
    assert repo.requests["req_test_length_repair"]["status"] == "SUCCEEDED"
    assert repo.attempts[0].finish_reason == "length"
    assert repo.attempts[0].failure_code == FailureCode.JSON_PARSE_ERROR
    assert any(issue.code == "TRUNCATED_OUTPUT" for issue in repo.attempts[0].issues)


@pytest.mark.asyncio
async def test_coerced_profile_is_not_returned_as_trusted_output() -> None:
    raw = '{"name":"Ann","email":"Evil <victim@corp.com>","age":true}'
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            ProviderResponse(success=True, raw_text=raw),
            ProviderResponse(success=True, raw_text=raw),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )
    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="x",
        request_id="r",
    )

    try:
        result = await service.execute(command)
    except GatewayError as err:
        assert err.code == FailureCode.VALIDATION_RETRY_EXHAUSTED
    else:
        pytest.fail(f"coerced payload was accepted: {result.data}")


@pytest.mark.asyncio
async def test_deeply_nested_json_records_failure_audit() -> None:
    raw = '{"a":' * 20_000 + "1" + "}" * 20_000
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    mock_provider = MockProvider(
        responses=[
            ProviderResponse(success=True, raw_text=raw),
            ProviderResponse(success=True, raw_text=raw),
        ]
    )
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )

    command = GenerationCommand(
        schema_name="customer_profile",
        schema_version="1",
        input_text="provider returned a deeply nested object",
        request_id="req_deep_nest",
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.VALIDATION_RETRY_EXHAUSTED
    assert exc_info.value.status_code == 422
    assert exc_info.value.details[0].code == "NESTING_TOO_DEEP"
    assert exc_info.value.details[0].layer == "PARSE"
    stored = repo.requests["req_deep_nest"]
    assert stored["status"] == "FAILED"
    assert stored["terminal_failure_code"] == FailureCode.VALIDATION_RETRY_EXHAUSTED.value
    assert repo.attempts
    assert all(attempt.failure_code == FailureCode.JSON_PARSE_ERROR for attempt in repo.attempts)


@pytest.mark.asyncio
async def test_schema_valid_long_decimal_reaches_terminal_state() -> None:
    """A schema-valid long decimal must fail validation instead of crashing.

    The audit row must leave RECEIVED.
    """
    amount = "9" * 28
    raw_text = (
        '{"invoice_number": "INV", "invoice_date": "2026-08-14", "currency": "USD",'
        ' "line_items": [{"description": "X", "quantity": "' + amount + '",'
        ' "unit_price": "1.00", "line_total": "' + amount + '"}],'
        ' "subtotal": "' + amount + '", "tax": "0.00", "total": "' + amount + '"}'
    )
    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    bad = ProviderResponse(success=True, raw_text=raw_text)
    mock_provider = MockProvider(responses=[bad, bad, bad])
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )
    request_id = "req_long_decimal"
    command = GenerationCommand(
        schema_name="invoice_extraction",
        schema_version="1",
        input_text="Invoice INV with a very large line amount",
        request_id=request_id,
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.VALIDATION_RETRY_EXHAUSTED
    stored = repo.requests[request_id]
    assert stored["status"] == "FAILED"
    assert stored["terminal_failure_code"] == FailureCode.VALIDATION_RETRY_EXHAUSTED.value


@pytest.mark.asyncio
async def test_unexpected_validator_exception_reaches_terminal_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unexpected validation crash must close the audit row as INTERNAL_ERROR."""

    def _boom(model: InvoiceExtractionV1, source_text: str = "") -> list[ValidationIssue]:
        raise RuntimeError("validator crashed")

    monkeypatch.setattr(InvoiceExtractionBusinessValidatorV1, "validate", staticmethod(_boom))

    registry = create_default_registry()
    repo = InMemoryGenerationRepository()
    raw_text = (
        '{"invoice_number": "INV-101", "invoice_date": "2026-08-20", "currency": "USD",'
        ' "line_items": [{"description": "Server", "quantity": "1", "unit_price": "100.00",'
        ' "line_total": "100.00"}],'
        ' "subtotal": "100.00", "tax": "10.00", "total": "110.00"}'
    )
    mock_provider = MockProvider(responses=[ProviderResponse(success=True, raw_text=raw_text)])
    service = StructuredGenerationService(
        registry=registry, provider=mock_provider, repository=repo
    )
    request_id = "req_validator_crash"
    command = GenerationCommand(
        schema_name="invoice_extraction",
        schema_version="1",
        input_text="Invoice INV-101",
        request_id=request_id,
    )

    with pytest.raises(GatewayError) as exc_info:
        await service.execute(command)

    assert exc_info.value.code == FailureCode.INTERNAL_ERROR
    stored = repo.requests[request_id]
    assert stored["status"] == "FAILED"
    assert stored["terminal_failure_code"] == FailureCode.INTERNAL_ERROR.value
