from __future__ import annotations

import json
from pathlib import Path

import pytest

from structured_output_gateway.domain.classifier import SchemaInvalid
from structured_output_gateway.domain.schema_validator import SchemaValidator
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1

FIXTURES = Path("tests/fixtures/examples")


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_spec_examples_validate() -> None:
    assert isinstance(
        SchemaValidator.validate(
            _load(FIXTURES / "customer_profile" / "valid-spec.json"), CustomerProfileV1
        ),
        CustomerProfileV1,
    )
    assert isinstance(
        SchemaValidator.validate(
            _load(FIXTURES / "invoice_extraction" / "valid-spec.json"), InvoiceExtractionV1
        ),
        InvoiceExtractionV1,
    )
    assert isinstance(
        SchemaValidator.validate(
            _load(FIXTURES / "support_ticket" / "valid-spec.json"), SupportTicketV1
        ),
        SupportTicketV1,
    )


def test_extra_field_is_schema_invalid() -> None:
    with pytest.raises(SchemaInvalid) as exc_info:
        SchemaValidator.validate(
            {"name": "A", "email": "a@b.co", "age": None, "extra": True},
            CustomerProfileV1,
        )
    issues = exc_info.value.issues
    assert issues
    assert all(issue.repairable for issue in issues)
    assert any("extra" in issue.code or issue.path.endswith("extra") for issue in issues)


def test_missing_email() -> None:
    with pytest.raises(SchemaInvalid) as exc_info:
        SchemaValidator.validate({"name": "A"}, CustomerProfileV1)
    codes = {issue.code for issue in exc_info.value.issues}
    paths = {issue.path for issue in exc_info.value.issues}
    assert "SCHEMA_REQUIRED_FIELD_MISSING" in codes
    assert "email" in paths


def test_age_string_does_not_coerce() -> None:
    with pytest.raises(SchemaInvalid):
        SchemaValidator.validate({"name": "A", "email": "a@b.co", "age": "35"}, CustomerProfileV1)


def test_invoice_money_number_fails() -> None:
    payload = _load(FIXTURES / "invoice_extraction" / "valid-spec.json")
    payload["total"] = 100
    with pytest.raises(SchemaInvalid):
        SchemaValidator.validate(payload, InvoiceExtractionV1)


def test_security_low_ticket_is_schema_valid() -> None:
    model = SchemaValidator.validate(
        {
            "title": "Possible breach",
            "category": "security",
            "priority": "low",
            "description": "User reports a suspicious login email.",
        },
        SupportTicketV1,
    )
    assert model.priority.value == "low"
