import json

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1


@given(st.integers(min_value=0, max_value=130))
def test_age_in_bounds_valid(age: int) -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": age})
    assert m.age == age


@given(st.integers().filter(lambda x: x < 0 or x > 130))
def test_age_out_of_bounds_rejected(age: int) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": age})


@given(st.integers(min_value=0, max_value=5))
def test_name_length_rejected_or_accepted(length: int) -> None:
    name = "a" * length
    if 1 <= length <= 200:
        m = CustomerProfileV1.model_validate({"name": name, "email": "john@example.com"})
        assert m.name == name
    else:
        with pytest.raises(ValidationError):
            CustomerProfileV1.model_validate({"name": name, "email": "john@example.com"})


@given(st.sampled_from(["200.001", "-1.00", "+5.00", "1e2", "NaN", "Infinity", "00.10", "007"]))
def test_money_malformed_rejected(value: str) -> None:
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
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ],
                "subtotal": value,
                "tax": "0.00",
                "total": "1.00",
            }
        )


@given(st.sampled_from(["0", "0.0", "0.00", "0.000"]))
def test_quantity_zero_rejected_property(qty: str) -> None:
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


def test_canonical_deterministic() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": 30})
    assert m.canonical_json() == m.canonical_json()


def test_round_trip_stability() -> None:
    m = InvoiceExtractionV1.model_validate(
        {
            "invoice_number": "INV-1",
            "invoice_date": "2026-08-14",
            "currency": "USD",
            "line_items": [
                {
                    "description": "X",
                    "quantity": "2.5",
                    "unit_price": "10.00",
                    "line_total": "25.00",
                }
            ],
            "subtotal": "25.00",
            "tax": "0.00",
            "total": "25.00",
        }
    )
    c1 = m.canonical_json()
    m2 = InvoiceExtractionV1.model_validate(json.loads(c1))
    assert m2.canonical_json() == c1


def test_support_ticket_round_trip() -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "Payment failed",
            "category": "billing",
            "priority": "high",
            "description": "The customer's card was charged but the subscription remains inactive.",
        }
    )
    c1 = m.canonical_json()
    m2 = SupportTicketV1.model_validate(json.loads(c1))
    assert m2.canonical_json() == c1
