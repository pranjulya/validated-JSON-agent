from __future__ import annotations

from decimal import Decimal

from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.types import quantize_money
from structured_output_gateway.domain.validation import (
    INVOICE_LINE_TOTAL_MISMATCH,
    INVOICE_SUBTOTAL_MISMATCH,
    INVOICE_TOTAL_MISMATCH,
    ValidationIssue,
    cap_issues,
    make_issue,
)

LINE_TOTAL_CODE = INVOICE_LINE_TOTAL_MISMATCH
SUBTOTAL_CODE = INVOICE_SUBTOTAL_MISMATCH
TOTAL_CODE = INVOICE_TOTAL_MISMATCH


class InvoiceExtractionV1Validator:
    """Mechanical arithmetic rules; collects every mismatch, capped at 20 issues."""

    def validate(
        self, model: InvoiceExtractionV1, source_input: str
    ) -> tuple[ValidationIssue, ...]:
        issues: list[ValidationIssue] = []

        for index, item in enumerate(model.line_items):
            expected = quantize_money(item.quantity * item.unit_price)
            if expected != item.line_total:
                issues.append(
                    make_issue(
                        code=INVOICE_LINE_TOTAL_MISMATCH,
                        path=f"line_items.{index}.line_total",
                        message="line_total must equal quantity × unit_price rounded to 2 decimals",
                    )
                )

        line_sum = quantize_money(sum((item.line_total for item in model.line_items), Decimal("0")))
        if line_sum != model.subtotal:
            issues.append(
                make_issue(
                    code=INVOICE_SUBTOTAL_MISMATCH,
                    path="subtotal",
                    message="subtotal must equal the sum of line_total values",
                )
            )

        expected_total = quantize_money(model.subtotal + model.tax)
        if expected_total != model.total:
            issues.append(
                make_issue(
                    code=INVOICE_TOTAL_MISMATCH,
                    path="total",
                    message="total must equal subtotal + tax",
                )
            )

        return cap_issues(issues)
