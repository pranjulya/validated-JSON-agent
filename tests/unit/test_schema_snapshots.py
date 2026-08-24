import json
import os
import pathlib

import pytest

from structured_output_gateway.domain.schema_projection import (
    OPENAI_STRUCTURED_OUTPUT_STRICT,
    SchemaProjector,
)
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1

GOLDEN_DIR = pathlib.Path("tests/golden/schemas")

MODELS = {
    "customer_profile.v1": CustomerProfileV1,
    "invoice_extraction.v1": InvoiceExtractionV1,
    "support_ticket.v1": SupportTicketV1,
}


def _golden_path(name: str) -> pathlib.Path:
    return GOLDEN_DIR / f"{name}.schema.json"


def _provider_golden_path(name: str) -> pathlib.Path:
    return GOLDEN_DIR / f"{name}.provider.schema.json"


def _dump_schema(model_cls: type) -> str:
    return json.dumps(model_cls.model_json_schema(), indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize("name", list(MODELS.keys()))
def test_snapshot_matches_golden(name: str) -> None:
    model_cls = MODELS[name]
    generated = _dump_schema(model_cls)
    golden_path = _golden_path(name)

    if os.environ.get("GOLDEN_UPDATE") == "1":
        golden_path.parent.mkdir(parents=True, exist_ok=True)
        golden_path.write_text(generated)
        return

    assert golden_path.exists(), f"golden file missing: {golden_path} (run with GOLDEN_UPDATE=1)"
    expected = golden_path.read_text()
    assert generated == expected, (
        f"schema drift for {name}: regenerate with GOLDEN_UPDATE=1 and review"
    )


def _dump_provider(model_cls: type) -> str:
    schema = SchemaProjector.provider_schema(model_cls, capability=OPENAI_STRUCTURED_OUTPUT_STRICT)
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize("name", list(MODELS.keys()))
def test_provider_projection_matches_provider_golden_and_differs_from_public(name: str) -> None:
    model_cls = MODELS[name]
    public = SchemaProjector.public_schema(model_cls)
    provider = SchemaProjector.provider_schema(
        model_cls, capability=OPENAI_STRUCTURED_OUTPUT_STRICT
    )
    provider_path = _provider_golden_path(name)
    dumped = _dump_provider(model_cls)

    if os.environ.get("GOLDEN_UPDATE") == "1":
        provider_path.parent.mkdir(parents=True, exist_ok=True)
        provider_path.write_text(dumped)
        return

    assert public == model_cls.model_json_schema()
    assert provider != public
    assert provider is not public
    assert provider_path.exists(), f"golden file missing: {provider_path}"
    assert dumped == provider_path.read_text()


@pytest.mark.parametrize("name", list(MODELS.keys()))
def test_schema_generation_deterministic(name: str) -> None:
    model_cls = MODELS[name]
    assert _dump_schema(model_cls) == _dump_schema(model_cls)


def test_money_schema_is_string_with_pattern() -> None:
    schema = InvoiceExtractionV1.model_json_schema()
    for field in ("subtotal", "tax", "total"):
        node = schema["properties"][field]
        assert node["type"] == "string"
        assert "pattern" in node


def test_quantity_schema_is_string_with_pattern() -> None:
    schema = InvoiceExtractionV1.model_json_schema()
    line_item_schema = schema["$defs"]["InvoiceLineItemV1"]
    assert line_item_schema["properties"]["quantity"]["type"] == "string"
    assert "pattern" in line_item_schema["properties"]["quantity"]


def test_additional_properties_false() -> None:
    for cls in MODELS.values():
        schema = cls.model_json_schema()
        assert schema["additionalProperties"] is False


def test_support_ticket_enums_present() -> None:
    schema = SupportTicketV1.model_json_schema()
    defs = schema["$defs"]
    assert set(defs["TicketCategory"]["enum"]) == {
        "billing",
        "technical",
        "account",
        "security",
        "other",
    }
    assert set(defs["TicketPriority"]["enum"]) == {"low", "medium", "high", "urgent"}
