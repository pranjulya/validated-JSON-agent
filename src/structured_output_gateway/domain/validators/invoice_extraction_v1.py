"""Business validator for invoice_extraction:v1."""

from decimal import ROUND_HALF_UP, Decimal

from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.types import ValidationIssue

TOLERANCE = Decimal("0.01")


class InvoiceExtractionBusinessValidatorV1:
    """Mechanical arithmetic business validator for invoice_extraction:v1."""

    @staticmethod
    def validate(model: InvoiceExtractionV1, source_text: str = "") -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        # 1. Validate line items arithmetic
        calculated_subtotal = Decimal("0.00")
        for idx, item in enumerate(model.line_items):
            qty = Decimal(item.quantity)
            unit_price = Decimal(item.unit_price)
            declared_line_total = Decimal(item.line_total)

            expected_line_total = (qty * unit_price).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if abs(declared_line_total - expected_line_total) > TOLERANCE:
                issues.append(
                    ValidationIssue(
                        code="INVOICE_LINE_TOTAL_MISMATCH",
                        path=f"line_items.{idx}.line_total",
                        message=f"Line item {idx + 1} total ({declared_line_total}) does not match quantity ({qty}) * unit_price ({unit_price}) = {expected_line_total}.",
                        repairable=True,
                        layer="BUSINESS",
                    )
                )
            calculated_subtotal += declared_line_total

        # 2. Validate subtotal
        declared_subtotal = Decimal(model.subtotal)
        if abs(declared_subtotal - calculated_subtotal) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="INVOICE_SUBTOTAL_MISMATCH",
                    path="subtotal",
                    message=f"Declared subtotal ({declared_subtotal}) does not match the sum of line item totals ({calculated_subtotal}).",
                    repairable=True,
                    layer="BUSINESS",
                )
            )

        # 3. Validate total = subtotal + tax
        declared_tax = Decimal(model.tax)
        declared_total = Decimal(model.total)
        expected_total = declared_subtotal + declared_tax
        if abs(declared_total - expected_total) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="INVOICE_TOTAL_MISMATCH",
                    path="total",
                    message=f"Declared total ({declared_total}) does not match subtotal ({declared_subtotal}) + tax ({declared_tax}) = {expected_total}.",
                    repairable=True,
                    layer="BUSINESS",
                )
            )

        return issues
