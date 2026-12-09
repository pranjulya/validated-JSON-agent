"""Unit tests for authoritative Pydantic v2 domain schemas."""

import re
from datetime import date

import pytest
from pydantic import ValidationError

from structured_output_gateway.domain.schema_projection import SchemaProjector
from structured_output_gateway.domain.schemas import (
    CustomerProfileV1,
    InvoiceExtractionV1,
    InvoiceLineItemV1,
    SupportTicketV1,
    TicketCategory,
    TicketPriority,
)


class TestCustomerProfileV1:
    def test_valid_profile_with_age(self) -> None:
        profile = CustomerProfileV1(name=" Alice Smith ", email="alice@example.com", age=28)
        assert profile.name == "Alice Smith"
        assert profile.email == "alice@example.com"
        assert profile.age == 28

    def test_valid_profile_without_age(self) -> None:
        profile = CustomerProfileV1(name="Bob Jones", email="bob@company.org")
        assert profile.name == "Bob Jones"
        assert profile.age is None

    def test_invalid_email(self) -> None:
        with pytest.raises(ValidationError):
            CustomerProfileV1(name="Charlie", email="not-an-email")

    def test_invalid_negative_age(self) -> None:
        with pytest.raises(ValidationError):
            CustomerProfileV1(name="Dave", email="dave@example.com", age=-1)

    def test_invalid_excessive_age(self) -> None:
        with pytest.raises(ValidationError):
            CustomerProfileV1(name="Eve", email="eve@example.com", age=150)

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            CustomerProfileV1.model_validate(
                {"name": "Frank", "email": "frank@test.com", "extra_field": "disallowed"}
            )


class TestInvoiceExtractionV1:
    def test_valid_invoice(self) -> None:
        invoice = InvoiceExtractionV1(
            invoice_number="INV-2026-001",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="Consulting Services",
                    quantity="2",
                    unit_price="150.00",
                    line_total="300.00",
                )
            ],
            subtotal="300.00",
            tax="30.00",
            total="330.00",
        )
        assert invoice.invoice_number == "INV-2026-001"
        assert invoice.currency == "USD"
        assert len(invoice.line_items) == 1

    def test_invalid_currency_code(self) -> None:
        with pytest.raises(ValidationError):
            InvoiceExtractionV1(
                invoice_number="INV-1",
                invoice_date=date(2026, 8, 14),
                currency="USDOLLARS",
                line_items=[
                    InvoiceLineItemV1(
                        description="Item",
                        quantity="1",
                        unit_price="10.00",
                        line_total="10.00",
                    )
                ],
                subtotal="10.00",
                tax="0.00",
                total="10.00",
            )

    def test_invalid_quantity_zero(self) -> None:
        with pytest.raises(ValidationError):
            InvoiceLineItemV1(
                description="Item",
                quantity="0",
                unit_price="10.00",
                line_total="0.00",
            )

    def test_invalid_decimal_format(self) -> None:
        with pytest.raises(ValidationError):
            InvoiceLineItemV1(
                description="Item",
                quantity="1.2345",  # More than 3 fractional digits
                unit_price="10.00",
                line_total="12.35",
            )

    def test_long_decimal_rejected_and_pattern_published(self) -> None:
        schema = InvoiceExtractionV1.model_json_schema()
        line_items = schema["$defs"]["InvoiceLineItemV1"]["properties"]
        quantity_pattern = line_items["quantity"]["pattern"]
        money_pattern = schema["properties"]["subtotal"]["pattern"]
        assert line_items["unit_price"]["pattern"] == money_pattern
        assert line_items["line_total"]["pattern"] == money_pattern
        assert schema["properties"]["tax"]["pattern"] == money_pattern
        assert schema["properties"]["total"]["pattern"] == money_pattern

        quantity_re = re.compile(quantity_pattern)
        money_re = re.compile(money_pattern)
        assert quantity_re.fullmatch("9" * 20)
        assert quantity_re.fullmatch("9" * 17 + ".999")
        assert quantity_re.fullmatch("9" * 21) is None
        assert quantity_re.fullmatch("9" * 28) is None
        assert money_re.fullmatch("0.00")
        assert money_re.fullmatch("9" * 20)
        assert money_re.fullmatch("9" * 18 + ".99")
        assert money_re.fullmatch("9" * 19 + ".99") is None
        assert money_re.fullmatch("9" * 28) is None

        provider = SchemaProjector.generate_provider_schema(
            InvoiceExtractionV1, "invoice_extraction"
        )
        projected_quantity = provider["schema"]["$defs"]["InvoiceLineItemV1"]["properties"][
            "quantity"
        ]["pattern"]
        assert projected_quantity == quantity_pattern

        with pytest.raises(ValidationError):
            InvoiceLineItemV1(
                description="Item",
                quantity="9" * 28,
                unit_price="1.00",
                line_total="1.00",
            )
        InvoiceLineItemV1(
            description="Item",
            quantity="9" * 20,
            unit_price="1.00",
            line_total="9" * 20,
        )


class TestSupportTicketV1:
    def test_valid_ticket(self) -> None:
        ticket = SupportTicketV1(
            title="Database connection timeout",
            category=TicketCategory.TECHNICAL,
            priority=TicketPriority.HIGH,
            description="Our primary database instance is refusing incoming connections on port 5432.",
        )
        assert ticket.category == TicketCategory.TECHNICAL
        assert ticket.priority == TicketPriority.HIGH

    def test_invalid_category_enum(self) -> None:
        with pytest.raises(ValidationError):
            SupportTicketV1.model_validate(
                {
                    "title": "Valid Title Here",
                    "category": "unknown_category",
                    "priority": "low",
                    "description": "Valid description of issue.",
                }
            )

    def test_title_too_short(self) -> None:
        with pytest.raises(ValidationError):
            SupportTicketV1(
                title="Bad",
                category=TicketCategory.BILLING,
                priority=TicketPriority.LOW,
                description="Valid description here for the ticket.",
            )
