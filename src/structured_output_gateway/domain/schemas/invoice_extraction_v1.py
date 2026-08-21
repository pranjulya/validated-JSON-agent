from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from structured_output_gateway.domain.types import CanonicalModel, DecimalString2, DecimalString3


def _trim(v: Any) -> Any:
    if isinstance(v, str):
        return v.strip()
    return v


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_strict_date(v: Any) -> Any:
    if isinstance(v, str):
        if not _DATE_RE.match(v):
            raise ValueError("date must be YYYY-MM-DD")
        try:
            return date.fromisoformat(v)
        except ValueError as err:
            raise ValueError("invalid calendar date") from err
    if isinstance(v, date):
        return v
    raise ValueError("date must be YYYY-MM-DD string")


StrictDate = Annotated[date, BeforeValidator(_parse_strict_date)]

TrimmedInvoiceNumber = Annotated[
    str, BeforeValidator(_trim), Field(min_length=1, max_length=100, strict=True)
]
TrimmedDescription = Annotated[
    str, BeforeValidator(_trim), Field(min_length=1, max_length=500, strict=True)
]
CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$", strict=True)]

SCHEMA_NAME = "invoice_extraction"
SCHEMA_VERSION = "1"


class InvoiceLineItemV1(CanonicalModel):
    """Single invoice line item (v1)."""

    description: TrimmedDescription
    quantity: DecimalString3
    unit_price: DecimalString2
    line_total: DecimalString2


class InvoiceExtractionV1(CanonicalModel):
    """Invoice extraction result (v1)."""

    invoice_number: TrimmedInvoiceNumber
    invoice_date: StrictDate
    currency: CurrencyCode
    line_items: Annotated[list[InvoiceLineItemV1], Field(min_length=1, max_length=200)]
    subtotal: DecimalString2
    tax: DecimalString2
    total: DecimalString2
