import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.types import CanonicalModel, quantize_money


def test_quantize_money_uses_round_half_up() -> None:
    assert quantize_money(Decimal("2.005")) == Decimal("2.01")
    assert quantize_money(Decimal("2.004")) == Decimal("2.00")


def test_canonical_model_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):

        class Dummy(CanonicalModel):
            x: str

        Dummy.model_validate({"x": "a", "extra": "b"})


def test_canonical_json_is_compact_and_utf8() -> None:
    m = CustomerProfileV1.model_validate({"name": "José", "email": "jose@example.com", "age": 30})
    c = m.canonical_json()
    assert "José" in c
    assert "\\u00e9" not in c
    assert json.loads(c) == {"name": "José", "email": "jose@example.com", "age": 30}
    assert ": " not in c
    assert ", " not in c


def test_canonical_json_field_order() -> None:
    inv = InvoiceExtractionV1.model_validate(
        {
            "invoice_number": "INV-1",
            "invoice_date": "2026-08-14",
            "currency": "USD",
            "line_items": [
                {"description": "X", "quantity": "1", "unit_price": "10.00", "line_total": "10.00"}
            ],
            "subtotal": "10.00",
            "tax": "0.00",
            "total": "10.00",
        }
    )
    c = inv.canonical_json()
    assert c.index('"invoice_number"') < c.index('"invoice_date"') < c.index('"currency"')
    assert c.index('"currency"') < c.index('"line_items"') < c.index('"subtotal"')


def test_canonical_json_deterministic() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": 35})
    assert m.canonical_json() == m.canonical_json()


def test_decimal_string_rejects_json_numbers() -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            {
                "invoice_number": "INV-1",
                "invoice_date": "2026-08-14",
                "currency": "USD",
                "line_items": [
                    {
                        "description": "X",
                        "quantity": "1",
                        "unit_price": 10.00,
                        "line_total": "10.00",
                    }
                ],
                "subtotal": "10.00",
                "tax": "0.00",
                "total": "10.00",
            }
        )


def test_decimal_string_rejects_leading_zeros() -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            {
                "invoice_number": "INV-1",
                "invoice_date": "2026-08-14",
                "currency": "USD",
                "line_items": [
                    {
                        "description": "X",
                        "quantity": "1",
                        "unit_price": "00.10",
                        "line_total": "0.10",
                    }
                ],
                "subtotal": "0.10",
                "tax": "0.00",
                "total": "0.10",
            }
        )


def test_quantity_zero_forms_rejected() -> None:
    for qty in ["0", "0.0", "0.00", "0.000"]:
        with pytest.raises(ValidationError):
            InvoiceExtractionV1.model_validate(
                {
                    "invoice_number": "INV-1",
                    "invoice_date": "2026-08-14",
                    "currency": "USD",
                    "line_items": [
                        {
                            "description": "X",
                            "quantity": qty,
                            "unit_price": "1.00",
                            "line_total": "0.00",
                        }
                    ],
                    "subtotal": "0.00",
                    "tax": "0.00",
                    "total": "0.00",
                }
            )
