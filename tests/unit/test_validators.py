"""Unit tests for mechanical domain business validators."""

from datetime import date

from structured_output_gateway.domain.schemas import (
    InvoiceExtractionV1,
    InvoiceLineItemV1,
    SupportTicketV1,
    TicketCategory,
    TicketPriority,
)
from structured_output_gateway.domain.validators import (
    InvoiceExtractionBusinessValidatorV1,
    SupportTicketBusinessValidatorV1,
)


class TestInvoiceBusinessValidator:
    def test_arithmetic_valid(self) -> None:
        validator = InvoiceExtractionBusinessValidatorV1()
        model = InvoiceExtractionV1(
            invoice_number="INV-100",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="Widget A",
                    quantity="3",
                    unit_price="25.50",
                    line_total="76.50",
                ),
                InvoiceLineItemV1(
                    description="Widget B",
                    quantity="2",
                    unit_price="10.00",
                    line_total="20.00",
                ),
            ],
            subtotal="96.50",
            tax="9.65",
            total="106.15",
        )
        issues = validator.validate(model)
        assert len(issues) == 0

    def test_line_total_mismatch(self) -> None:
        validator = InvoiceExtractionBusinessValidatorV1()
        model = InvoiceExtractionV1(
            invoice_number="INV-100",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="Widget A",
                    quantity="2",
                    unit_price="50.00",
                    line_total="90.00",  # Incorrect (should be 100.00)
                )
            ],
            subtotal="90.00",
            tax="10.00",
            total="100.00",
        )
        issues = validator.validate(model)
        assert any(i.code == "INVOICE_LINE_TOTAL_MISMATCH" for i in issues)

    def test_subtotal_mismatch(self) -> None:
        validator = InvoiceExtractionBusinessValidatorV1()
        model = InvoiceExtractionV1(
            invoice_number="INV-100",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="Item",
                    quantity="1",
                    unit_price="50.00",
                    line_total="50.00",
                )
            ],
            subtotal="60.00",  # Mismatch (sum of line totals is 50.00)
            tax="5.00",
            total="65.00",
        )
        issues = validator.validate(model)
        assert any(i.code == "INVOICE_SUBTOTAL_MISMATCH" for i in issues)

    def test_total_mismatch(self) -> None:
        validator = InvoiceExtractionBusinessValidatorV1()
        model = InvoiceExtractionV1(
            invoice_number="INV-100",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="Item",
                    quantity="1",
                    unit_price="50.00",
                    line_total="50.00",
                )
            ],
            subtotal="50.00",
            tax="5.00",
            total="60.00",  # Mismatch (50.00 + 5.00 = 55.00)
        )
        issues = validator.validate(model)
        assert any(i.code == "INVOICE_TOTAL_MISMATCH" for i in issues)

    def test_schema_valid_long_decimal_is_out_of_range(self) -> None:
        """A schema-valid product that exceeds Decimal precision must not raise."""
        validator = InvoiceExtractionBusinessValidatorV1()
        # 20 significant digits on each factor: the product does not fit in
        # the default precision-28 context, but both strings match the schema.
        quantity = "9" * 17 + ".999"
        unit_price = "9" * 18 + ".99"
        model = InvoiceExtractionV1(
            invoice_number="INV",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="X",
                    quantity=quantity,
                    unit_price=unit_price,
                    line_total="0.00",
                )
            ],
            subtotal="0.00",
            tax="0.00",
            total="0.00",
        )
        issues = validator.validate(model)
        assert any(issue.code == "INVOICE_AMOUNT_OUT_OF_RANGE" for issue in issues)

    def test_twenty_digit_amount_matches(self) -> None:
        validator = InvoiceExtractionBusinessValidatorV1()
        amount = "9" * 20
        model = InvoiceExtractionV1(
            invoice_number="INV",
            invoice_date=date(2026, 8, 14),
            currency="USD",
            line_items=[
                InvoiceLineItemV1(
                    description="X",
                    quantity=amount,
                    unit_price="1.00",
                    line_total=amount,
                )
            ],
            subtotal=amount,
            tax="0.00",
            total=amount,
        )
        assert validator.validate(model) == []


class TestSupportTicketBusinessValidator:
    def test_security_ticket_with_high_priority_valid(self) -> None:
        validator = SupportTicketBusinessValidatorV1()
        ticket = SupportTicketV1(
            title="Unauthorized login attempt",
            category=TicketCategory.SECURITY,
            priority=TicketPriority.HIGH,
            description="Multiple suspicious login attempts from unknown IP address.",
        )
        issues = validator.validate(ticket)
        assert len(issues) == 0

    def test_security_ticket_with_low_priority_invalid(self) -> None:
        validator = SupportTicketBusinessValidatorV1()
        ticket = SupportTicketV1(
            title="Potential password leak",
            category=TicketCategory.SECURITY,
            priority=TicketPriority.LOW,
            description="Customer reports credentials found on pastebin.",
        )
        issues = validator.validate(ticket)
        assert len(issues) == 1
        assert issues[0].code == "SECURITY_TICKET_PRIORITY_TOO_LOW"
