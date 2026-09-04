"""Unit tests for authoritative Pydantic v2 domain schemas."""

from datetime import date

import pytest
from pydantic import ValidationError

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
