from __future__ import annotations

import json

import pytest

from structured_output_gateway.domain.schema_projection import (
    GATEWAY_SCHEMA_NAME_KEY,
    OPENAI_STRUCTURED_OUTPUT_STRICT,
    ProjectionError,
    SchemaProjector,
    provider_schema_name,
)
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
from structured_output_gateway.domain.types import CanonicalModel

V1_MODELS = (CustomerProfileV1, InvoiceExtractionV1, SupportTicketV1)


def _provider(model: type[CanonicalModel]) -> dict:
    return SchemaProjector.provider_schema(model, capability=OPENAI_STRUCTURED_OUTPUT_STRICT)


def test_public_equals_model_json_schema() -> None:
    for model in V1_MODELS:
        assert SchemaProjector.public_schema(model) == model.model_json_schema()


def test_capability_required() -> None:
    with pytest.raises(ProjectionError):
        SchemaProjector.provider_schema(CustomerProfileV1)
    with pytest.raises(ProjectionError):
        SchemaProjector.provider_schema(CustomerProfileV1, capability="other")


def test_provider_differs_from_public_and_is_not_same_object() -> None:
    for model in V1_MODELS:
        public = SchemaProjector.public_schema(model)
        provider = _provider(model)
        assert provider != public
        assert provider is not public
        assert json.dumps(public, sort_keys=True) != json.dumps(provider, sort_keys=True)


def test_provider_schema_stamps_stable_identifier() -> None:
    assert provider_schema_name(CustomerProfileV1) == "customer_profile_v1"
    provider = _provider(CustomerProfileV1)
    assert provider[GATEWAY_SCHEMA_NAME_KEY] == "customer_profile_v1"
    assert _provider(InvoiceExtractionV1)[GATEWAY_SCHEMA_NAME_KEY] == "invoice_extraction_v1"
    assert _provider(SupportTicketV1)[GATEWAY_SCHEMA_NAME_KEY] == "support_ticket_v1"


def test_customer_provider_schema_nullable_age_and_drops_format() -> None:
    provider = _provider(CustomerProfileV1)
    assert provider["additionalProperties"] is False
    assert set(provider["required"]) == {"name", "email", "age"}
    email = provider["properties"]["email"]
    assert email["type"] == "string"
    assert "format" not in email
    assert "maxLength" not in email
    age = provider["properties"]["age"]
    assert age["type"] == ["integer", "null"]
    assert "anyOf" not in age
    assert "minimum" not in age
    assert "maximum" not in age
    assert "default" not in age
    assert "title" not in age


def test_invoice_provider_schema_drops_patterns_keeps_string_money() -> None:
    provider = _provider(InvoiceExtractionV1)
    for field in ("subtotal", "tax", "total"):
        node = provider["properties"][field]
        assert node["type"] == "string"
        assert "pattern" not in node
    line = provider["$defs"]["InvoiceLineItemV1"]
    assert line["additionalProperties"] is False
    assert set(line["required"]) == set(line["properties"])
    for field in ("quantity", "unit_price", "line_total"):
        assert line["properties"][field]["type"] == "string"
        assert "pattern" not in line["properties"][field]
    date = provider["properties"]["invoice_date"]
    assert date["type"] == "string"
    assert "format" not in date


def test_support_provider_schema_keeps_enums_and_forbids_extra() -> None:
    provider = _provider(SupportTicketV1)
    assert provider["additionalProperties"] is False
    assert set(provider["required"]) == {"title", "category", "priority", "description"}
    assert set(provider["$defs"]["TicketCategory"]["enum"]) == {
        "billing",
        "technical",
        "account",
        "security",
        "other",
    }
    assert set(provider["$defs"]["TicketPriority"]["enum"]) == {"low", "medium", "high", "urgent"}


def test_mutating_returned_dict_does_not_affect_next_call() -> None:
    first = SchemaProjector.public_schema(CustomerProfileV1)
    first["__probe"] = "mutated"
    second = SchemaProjector.public_schema(CustomerProfileV1)
    assert "__probe" not in second
    provider = _provider(CustomerProfileV1)
    provider["__probe"] = "mutated"
    assert "__probe" not in _provider(CustomerProfileV1)


def test_unprojectable_union_fails_closed() -> None:
    class BadUnion(CanonicalModel):
        value: int | str

    with pytest.raises(ProjectionError, match="anyOf"):
        _provider(BadUnion)
