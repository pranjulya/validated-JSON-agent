from __future__ import annotations

import json
from pathlib import Path

import pytest

from structured_output_gateway.application.pipeline import PipelineSuccess, run_pipeline
from structured_output_gateway.domain.classifier import (
    BusinessInvalid,
    FailureClassifier,
    ParseFailed,
    SchemaInvalid,
)
from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.registry import SchemaKey, build_default_registry
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
from structured_output_gateway.ports.provider import ProviderSuccess, Usage

FIXTURES = Path("tests/fixtures/examples")
REGISTRY = build_default_registry()


def _success(*, payload: object = None, text: str | None = None) -> ProviderSuccess:
    return ProviderSuccess(
        payload=payload,  # type: ignore[arg-type]
        text=text,
        usage=Usage(),
        provider_request_id=None,
        finish_reason="stop",
        refused=False,
    )


def _definition(name: str):
    return REGISTRY.resolve(SchemaKey(name=name, version="1"))


def test_customer_spec_example_canonical() -> None:
    raw = (FIXTURES / "customer_profile" / "valid-spec.json").read_text()
    result = run_pipeline(_success(text=raw), _definition("customer_profile"), "source")
    expected = CustomerProfileV1.model_validate_json(raw).canonical_json()
    assert isinstance(result, PipelineSuccess)
    assert result.canonical_json == expected


def test_invoice_pretty_print_still_canonical_money() -> None:
    data = json.loads((FIXTURES / "invoice_extraction" / "valid-spec.json").read_text())
    pretty = json.dumps(data, indent=4)
    result = run_pipeline(_success(text=pretty), _definition("invoice_extraction"), "invoice")
    expected = InvoiceExtractionV1.model_validate(data).canonical_json()
    assert result.canonical_json == expected
    assert '"100.00"' in result.canonical_json


def test_support_spec_example() -> None:
    data = json.loads((FIXTURES / "support_ticket" / "valid-spec.json").read_text())
    result = run_pipeline(_success(payload=data), _definition("support_ticket"), "ticket")
    assert result.canonical_json == SupportTicketV1.model_validate(data).canonical_json()


def test_invoice_total_mismatch_is_business_invalid() -> None:
    data = json.loads((FIXTURES / "invoice_extraction" / "valid-spec.json").read_text())
    data["total"] = "0.00"
    with pytest.raises(BusinessInvalid) as exc_info:
        run_pipeline(_success(payload=data), _definition("invoice_extraction"), "invoice")
    assert any(issue.code == "INVOICE_TOTAL_MISMATCH" for issue in exc_info.value.issues)


def test_security_low_is_business_invalid() -> None:
    payload = {
        "title": "Possible breach",
        "category": "security",
        "priority": "low",
        "description": "User reports a suspicious login email.",
    }
    with pytest.raises(BusinessInvalid) as exc_info:
        run_pipeline(_success(payload=payload), _definition("support_ticket"), "ticket")
    assert any(issue.code == "SECURITY_TICKET_PRIORITY_TOO_LOW" for issue in exc_info.value.issues)


def test_customer_ignores_contradictory_source() -> None:
    data = json.loads((FIXTURES / "customer_profile" / "valid-spec.json").read_text())
    result = run_pipeline(
        _success(payload=data),
        _definition("customer_profile"),
        "There is no email in this source.",
    )
    assert isinstance(result, PipelineSuccess)


def test_malformed_text_classifies_as_parse_error() -> None:
    with pytest.raises(ParseFailed) as exc_info:
        run_pipeline(_success(text="not json"), _definition("customer_profile"), "x")
    failure = FailureClassifier.classify(exc_info.value)
    assert failure.code is FailureCode.JSON_PARSE_ERROR


def test_extra_field_classifies_as_schema_error() -> None:
    payload = {
        "name": "John Smith",
        "email": "john@example.com",
        "age": 35,
        "ssn": "SECRET-PII-999",
    }
    with pytest.raises(SchemaInvalid) as exc_info:
        run_pipeline(_success(payload=payload), _definition("customer_profile"), "x")
    failure = FailureClassifier.classify(exc_info.value)
    assert failure.code is FailureCode.SCHEMA_VALIDATION_ERROR
    for issue in exc_info.value.issues:
        assert "SECRET-PII-999" not in issue.message
        assert "ssn" not in issue.message.lower() or issue.path == "ssn"


def test_canonical_uses_model_key_order_not_provider() -> None:
    text = '{"age": 35, "email": "john@example.com", "name": "John Smith"}'
    result = run_pipeline(_success(text=text), _definition("customer_profile"), "x")
    expected = CustomerProfileV1.model_validate_json(text).canonical_json()
    assert result.canonical_json == expected
    assert result.canonical_json.index("name") < result.canonical_json.index("email")


def test_schema_failure_does_not_emit_business_codes() -> None:
    with pytest.raises(SchemaInvalid) as exc_info:
        run_pipeline(
            _success(payload={"title": "x"}),
            _definition("support_ticket"),
            "x",
        )
    codes = {issue.code for issue in exc_info.value.issues}
    assert "SECURITY_TICKET_PRIORITY_TOO_LOW" not in codes
