"""Schema definition for invoice_extraction:v1."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Coefficient length, not the integer-part length. The default Decimal context
# has precision 28; a longer coefficient makes business arithmetic raise.
MAX_SIGNIFICANT_DIGITS = 20


def _decimal_pattern(max_fractional_digits: int) -> str:
    """Non-negative decimal with no leading zero and a bounded coefficient.

    Fractional digits count toward the coefficient, so each extra decimal place
    shortens the longest allowed integer part. ``0`` and ``0.00`` stay valid.
    """
    parts = [rf"(?:0|[1-9]\d{{0,{MAX_SIGNIFICANT_DIGITS - 1}}})"]
    for places in range(1, max_fractional_digits + 1):
        integer_span = MAX_SIGNIFICANT_DIGITS - places - 1
        parts.append(rf"(?:0|[1-9]\d{{0,{integer_span}}})\.\d{{{places}}}")
    return "^(?:" + "|".join(parts) + ")$"


DECIMAL_AT_MOST_2_PLACES_PATTERN = _decimal_pattern(2)
DECIMAL_AT_MOST_3_PLACES_PATTERN = _decimal_pattern(3)
DECIMAL_AT_MOST_2_PLACES = re.compile(DECIMAL_AT_MOST_2_PLACES_PATTERN)
DECIMAL_AT_MOST_3_PLACES = re.compile(DECIMAL_AT_MOST_3_PLACES_PATTERN)
CURRENCY_REGEX = re.compile(r"^[A-Z]{3}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class InvoiceLineItemV1(BaseModel):
    """Line item within an invoice."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    description: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Description of line item",
    )
    quantity: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_3_PLACES_PATTERN},
        description=(
            "Quantity of items, a positive decimal string with at most 3 fractional digits "
            "and at most 20 significant digits"
        ),
    )
    unit_price: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_2_PLACES_PATTERN},
        description=(
            "Unit price per item as a non-negative decimal string with at most 2 fractional "
            "digits and at most 20 significant digits"
        ),
    )
    line_total: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_2_PLACES_PATTERN},
        description=(
            "Calculated total for line item as a non-negative decimal string with at most "
            "2 fractional digits and at most 20 significant digits"
        ),
    )

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, v: str) -> str:
        trimmed = v.strip()
        if not DECIMAL_AT_MOST_3_PLACES.match(trimmed):
            raise ValueError(
                "Quantity must be a positive decimal string with at most 3 decimal places "
                f"and at most {MAX_SIGNIFICANT_DIGITS} significant digits"
            )
        try:
            d = Decimal(trimmed)
            if d <= 0:
                raise ValueError("Quantity must be strictly greater than zero")
        except InvalidOperation as err:
            raise ValueError("Quantity is not a valid decimal") from err
        return trimmed

    @field_validator("unit_price", "line_total")
    @classmethod
    def validate_money_fields(cls, v: str) -> str:
        trimmed = v.strip()
        if not DECIMAL_AT_MOST_2_PLACES.match(trimmed):
            raise ValueError(
                "Amount must be a non-negative decimal string with at most 2 decimal places "
                f"and at most {MAX_SIGNIFICANT_DIGITS} significant digits"
            )
        try:
            d = Decimal(trimmed)
            if d < 0:
                raise ValueError("Amount cannot be negative")
        except InvalidOperation as err:
            raise ValueError("Invalid decimal amount") from err
        return trimmed


class InvoiceExtractionV1(BaseModel):
    """Invoice extraction model v1."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    invoice_number: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Unique invoice number identifier",
    )
    invoice_date: date = Field(
        ...,
        description="Invoice date in ISO format (YYYY-MM-DD)",
    )
    currency: str = Field(
        ...,
        description="3-letter uppercase ISO 4217 currency code",
    )
    line_items: list[InvoiceLineItemV1] = Field(
        ...,
        min_length=1,
        max_length=200,
        description="List of line items on the invoice",
    )
    subtotal: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_2_PLACES_PATTERN},
        description="Sum of all line items before tax, at most 20 significant digits",
    )
    tax: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_2_PLACES_PATTERN},
        description="Applicable tax amount, at most 20 significant digits",
    )
    total: str = Field(
        ...,
        json_schema_extra={"pattern": DECIMAL_AT_MOST_2_PLACES_PATTERN},
        description="Final total invoice amount (subtotal + tax), at most 20 significant digits",
    )

    @field_validator("invoice_date", mode="before")
    @classmethod
    def reject_rewritten_invoice_date(cls, value: object) -> object:
        """Accept a real calendar date only. Datetimes must not be stored as a date."""
        if isinstance(value, datetime):
            raise ValueError("Invoice date must be a calendar date in YYYY-MM-DD form")
        if isinstance(value, date):
            return value
        if isinstance(value, str) and ISO_DATE.fullmatch(value):
            try:
                date.fromisoformat(value)
            except ValueError as err:
                raise ValueError(
                    "Invoice date must be a real calendar date in YYYY-MM-DD form"
                ) from err
            return value
        raise ValueError("Invoice date must be a calendar date in YYYY-MM-DD form")

    @field_validator("currency", mode="before")
    @classmethod
    def validate_currency(cls, value: object) -> str:
        # Match the raw token. The public schema requires uppercase and does not case-fold.
        if isinstance(value, str) and CURRENCY_REGEX.fullmatch(value):
            return value
        raise ValueError("Currency must be a 3-letter uppercase code (e.g. USD, EUR, GBP)")

    @field_validator("subtotal", "tax", "total")
    @classmethod
    def validate_totals(cls, v: str) -> str:
        trimmed = v.strip()
        if not DECIMAL_AT_MOST_2_PLACES.match(trimmed):
            raise ValueError(
                "Total amounts must be non-negative decimals with at most 2 decimal places "
                f"and at most {MAX_SIGNIFICANT_DIGITS} significant digits"
            )
        try:
            d = Decimal(trimmed)
            if d < 0:
                raise ValueError("Total amount cannot be negative")
        except InvalidOperation as err:
            raise ValueError("Invalid decimal total") from err
        return trimmed
