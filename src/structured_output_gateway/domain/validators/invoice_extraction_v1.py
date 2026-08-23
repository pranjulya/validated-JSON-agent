from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.validation import (
    MAX_ISSUES_PER_VALIDATION,
    ValidationIssue,
)

_TWO_PLACES = Decimal("0.01")

LINE_TOTAL_CODE = "INVOICE_LINE_TOTAL_MISMATCH"
SUBTOTAL_CODE = "INVOICE_SUBTOTAL_MISMATCH"
TOTAL_CODE = "INVOICE_TOTAL_MISMATCH"


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


class InvoiceExtractionV1Validator:
    """Mechanical arithmetic rules; collects every mismatch, capped at 20 issues."""

    def validate(
        self, model: InvoiceExtractionV1, source_input: str
    ) -> tuple[ValidationIssue, ...]:
        issues: list[ValidationIssue] = []

        for index, item in enumerate(model.line_items):
            expected = _quantize(item.quantity * item.unit_price)
            if expected != item.line_total:
                issues.append(
                    ValidationIssue(
                        code=LINE_TOTAL_CODE,
                        path=f"line_items.{index}.line_total",
                        message="line_total must equal quantity × unit_price rounded to 2 decimals",
                        repairable=True,
                    )
                )

        line_sum = _quantize(sum((item.line_total for item in model.line_items), Decimal("0")))
        if line_sum != model.subtotal:
            issues.append(
                ValidationIssue(
                    code=SUBTOTAL_CODE,
                    path="subtotal",
                    message="subtotal must equal the sum of line_total values",
                    repairable=True,
                )
            )

        expected_total = _quantize(model.subtotal + model.tax)
        if expected_total != model.total:
            issues.append(
                ValidationIssue(
                    code=TOTAL_CODE,
                    path="total",
                    message="total must equal subtotal + tax",
                    repairable=True,
                )
            )

        return tuple(issues[:MAX_ISSUES_PER_VALIDATION])
