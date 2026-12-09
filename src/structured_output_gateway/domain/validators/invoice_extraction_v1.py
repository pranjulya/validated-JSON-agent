"""Business validator for invoice_extraction:v1."""

from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation, Overflow, localcontext

from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.types import ValidationIssue

TOLERANCE = Decimal("0.01")
# Same precision as the process-wide default. Results that do not fit are
# reported as out of range; traps stay off so quantize cannot raise.
_DECIMAL_PRECISION = 28


def _fits(ctx: Context, value: Decimal) -> bool:
    """Return whether ``value`` is a finite result under the working context."""
    return bool(value.is_finite() and not ctx.flags[InvalidOperation] and not ctx.flags[Overflow])


def _amount_out_of_range(path: str) -> ValidationIssue:
    return ValidationIssue(
        code="INVOICE_AMOUNT_OUT_OF_RANGE",
        path=path,
        message="Invoice amount is outside the supported decimal range.",
        repairable=True,
        layer="BUSINESS",
    )


class InvoiceExtractionBusinessValidatorV1:
    """Mechanical arithmetic business validator for invoice_extraction:v1."""

    @staticmethod
    def validate(model: InvoiceExtractionV1, source_text: str = "") -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        # ``as ctx`` is the active copy. Arithmetic flags are recorded there,
        # not on the Context object passed into localcontext.
        with localcontext(Context(prec=_DECIMAL_PRECISION, traps=[])) as ctx:
            # 1. Validate line items arithmetic
            calculated_subtotal = Decimal("0.00")
            for idx, item in enumerate(model.line_items):
                qty = Decimal(item.quantity)
                unit_price = Decimal(item.unit_price)
                declared_line_total = Decimal(item.line_total)

                ctx.clear_flags()
                expected_line_total = (qty * unit_price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if not _fits(ctx, expected_line_total):
                    issues.append(_amount_out_of_range(f"line_items.{idx}.line_total"))
                    return issues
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
                ctx.clear_flags()
                calculated_subtotal += declared_line_total
                if not _fits(ctx, calculated_subtotal):
                    issues.append(_amount_out_of_range("subtotal"))
                    return issues

            # 2. Validate subtotal
            declared_subtotal = Decimal(model.subtotal)
            ctx.clear_flags()
            subtotal_gap = abs(declared_subtotal - calculated_subtotal)
            if not _fits(ctx, subtotal_gap):
                issues.append(_amount_out_of_range("subtotal"))
                return issues
            if subtotal_gap > TOLERANCE:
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
            ctx.clear_flags()
            expected_total = declared_subtotal + declared_tax
            if not _fits(ctx, expected_total):
                issues.append(_amount_out_of_range("total"))
                return issues
            ctx.clear_flags()
            total_gap = abs(declared_total - expected_total)
            if not _fits(ctx, total_gap):
                issues.append(_amount_out_of_range("total"))
                return issues
            if total_gap > TOLERANCE:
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
