import json

import pytest
from pydantic import ValidationError

from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1


def _valid_invoice(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "invoice_number": "INV-101",
        "invoice_date": "2026-08-14",
        "currency": "USD",
        "line_items": [
            {
                "description": "Consulting",
                "quantity": "2",
                "unit_price": "100.00",
                "line_total": "200.00",
            }
        ],
        "subtotal": "200.00",
        "tax": "45.90",
        "total": "245.90",
    }
    base.update(overrides)
    return base


def test_spec_example_valid() -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice())
    d = json.loads(m.canonical_json())
    assert d["invoice_number"] == "INV-101"
    assert d["invoice_date"] == "2026-08-14"
    assert d["currency"] == "USD"
    assert d["line_items"][0]["quantity"] == "2"
    assert d["subtotal"] == "200.00"
    assert d["tax"] == "45.90"
    assert d["total"] == "245.90"


@pytest.mark.parametrize("count", [1, 200])
def test_line_items_boundary_valid(count: int) -> None:
    m = InvoiceExtractionV1.model_validate(
        _valid_invoice(
            line_items=[
                {
                    "description": f"Item {i}",
                    "quantity": "1",
                    "unit_price": "1.00",
                    "line_total": "1.00",
                }
                for i in range(count)
            ],
            subtotal="1.00" if count == 1 else f"{count}.00",
            tax="0.00",
            total="1.00" if count == 1 else f"{count}.00",
        )
    )
    assert len(m.line_items) == count


@pytest.mark.parametrize("count", [0, 201])
def test_line_items_boundary_rejected(count: int) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": f"Item {i}",
                        "quantity": "1",
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                    for i in range(count)
                ]
            )
        )


@pytest.mark.parametrize("value", ["a", "a" * 100])
def test_invoice_number_boundary_valid(value: str) -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice(invoice_number=value))
    assert m.invoice_number == value


@pytest.mark.parametrize("value", ["", "a" * 101])
def test_invoice_number_boundary_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(_valid_invoice(invoice_number=value))


def test_invoice_number_trimmed() -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice(invoice_number="  INV-1  "))
    assert m.invoice_number == "INV-1"


def test_invoice_date_valid() -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice(invoice_date="2026-08-14"))
    assert json.loads(m.canonical_json())["invoice_date"] == "2026-08-14"


@pytest.mark.parametrize(
    "value", ["2026-02-30", "08/14/2026", "2026-08-14T00:00:00Z", "2026-08-14T00:00:00"]
)
def test_invoice_date_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(_valid_invoice(invoice_date=value))


@pytest.mark.parametrize("value", ["USD", "EUR", "JPY"])
def test_currency_valid(value: str) -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice(currency=value))
    assert m.currency == value


@pytest.mark.parametrize("value", ["usd", "US", "USDD", "US1", " USD", ""])
def test_currency_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(_valid_invoice(currency=value))


@pytest.mark.parametrize("value", ["200", "200.0", "200.00", "0", "0.1"])
def test_money_valid_and_canonicalizes(value: str) -> None:
    m = InvoiceExtractionV1.model_validate(_valid_invoice(subtotal=value, total=value, tax="0.00"))
    d = json.loads(m.canonical_json())
    assert (
        d["subtotal"] == "200.00" if value.startswith("200") else d["subtotal"] in ("0.00", "0.10")
    )


def test_large_precision_money_roundtrip() -> None:
    m = InvoiceExtractionV1.model_validate(
        _valid_invoice(
            subtotal="12345678901234567890.12", total="12345678901234567890.12", tax="0.00"
        )
    )
    assert json.loads(m.canonical_json())["subtotal"] == "12345678901234567890.12"


@pytest.mark.parametrize(
    "value", ["200.001", "-1.00", "+5.00", "1e2", "NaN", "Infinity", "00.10", "007"]
)
def test_money_invalid_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(_valid_invoice(subtotal=value))


def test_money_json_number_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": "1",
                        "unit_price": 100.00,
                        "line_total": "100.00",
                    }
                ]
            )
        )


@pytest.mark.parametrize("qty", ["0", "0.0", "0.000"])
def test_quantity_zero_rejected(qty: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": qty,
                        "unit_price": "1.00",
                        "line_total": "0.00",
                    }
                ]
            )
        )


def test_quantity_valid_preserves_scale() -> None:
    for qty in ["2", "2.5", "0.001"]:
        m = InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": qty,
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ]
            )
        )
        assert json.loads(m.canonical_json())["line_items"][0]["quantity"] == qty


@pytest.mark.parametrize("qty", ["2.0001", "-2", "00.10"])
def test_quantity_invalid_rejected(qty: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": qty,
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ]
            )
        )


def test_line_item_missing_field_nested_path() -> None:
    with pytest.raises(ValidationError) as exc:
        InvoiceExtractionV1.model_validate(
            _valid_invoice(line_items=[{"description": "X", "quantity": "1", "unit_price": "1.00"}])
        )
    locs = [e["loc"] for e in exc.value.errors()]
    assert any("line_total" in str(loc) for loc in locs)


def test_line_item_extra_field_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": "1",
                        "unit_price": "1.00",
                        "line_total": "1.00",
                        "extra": "x",
                    }
                ]
            )
        )


def test_extra_top_level_field_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        InvoiceExtractionV1.model_validate({**_valid_invoice(), "extra": "x"})


def test_line_item_description_trimmed() -> None:
    m = InvoiceExtractionV1.model_validate(
        _valid_invoice(
            line_items=[
                {
                    "description": "  hello world  ",
                    "quantity": "1",
                    "unit_price": "1.00",
                    "line_total": "1.00",
                }
            ]
        )
    )
    assert m.line_items[0].description == "hello world"


def test_line_item_description_whitespace_only_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "   ",
                        "quantity": "1",
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ]
            )
        )


@pytest.mark.parametrize("desc", ["a", "a" * 500])
def test_line_item_description_boundary_valid(desc: str) -> None:
    m = InvoiceExtractionV1.model_validate(
        _valid_invoice(
            line_items=[
                {"description": desc, "quantity": "1", "unit_price": "1.00", "line_total": "1.00"}
            ]
        )
    )
    assert m.line_items[0].description == desc


@pytest.mark.parametrize("desc", ["", "a" * 501])
def test_line_item_description_boundary_rejected(desc: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": desc,
                        "quantity": "1",
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ]
            )
        )


def test_arithmetic_mismatch_passes_schema_layering() -> None:
    m = InvoiceExtractionV1.model_validate(
        _valid_invoice(
            line_items=[
                {
                    "description": "X",
                    "quantity": "2",
                    "unit_price": "100.00",
                    "line_total": "999.00",
                }
            ],
            subtotal="999.00",
            total="999.00",
            tax="0.00",
        )
    )
    assert m.line_items[0].line_total is not None


@pytest.mark.parametrize("value", ["200\n", "200.00\n", "200.0\n"])
def test_money_trailing_newline_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(_valid_invoice(subtotal=value))


@pytest.mark.parametrize("value", ["2\n", "2.5\n", "0.001\n"])
def test_quantity_trailing_newline_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        InvoiceExtractionV1.model_validate(
            _valid_invoice(
                line_items=[
                    {
                        "description": "X",
                        "quantity": value,
                        "unit_price": "1.00",
                        "line_total": "1.00",
                    }
                ]
            )
        )


def test_model_dump_python_mode_revalidates() -> None:
    m = InvoiceExtractionV1.model_validate(
        {
            "invoice_number": "INV-1",
            "invoice_date": "2026-08-14",
            "currency": "USD",
            "line_items": [
                {"description": "X", "quantity": "2", "unit_price": "10.00", "line_total": "20.00"}
            ],
            "subtotal": "20.00",
            "tax": "0.00",
            "total": "20.00",
        }
    )
    m2 = InvoiceExtractionV1.model_validate(m.model_dump())
    assert m2.canonical_json() == m.canonical_json()
