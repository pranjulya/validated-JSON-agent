from __future__ import annotations

import json

from structured_output_gateway.domain.schema_projection import SchemaProjector
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1


def test_public_equals_model_json_schema() -> None:
    for model in (CustomerProfileV1, InvoiceExtractionV1, SupportTicketV1):
        assert SchemaProjector.public_schema(model) == model.model_json_schema()


def test_provider_equals_public_but_not_same_object() -> None:
    for model in (CustomerProfileV1, InvoiceExtractionV1, SupportTicketV1):
        public = SchemaProjector.public_schema(model)
        provider = SchemaProjector.provider_schema(model)
        assert public == provider
        assert public is not provider
        assert json.dumps(public, sort_keys=True) == json.dumps(provider, sort_keys=True)


def test_mutating_returned_dict_does_not_affect_next_call() -> None:
    first = SchemaProjector.public_schema(CustomerProfileV1)
    first["__probe"] = "mutated"
    second = SchemaProjector.public_schema(CustomerProfileV1)
    assert "__probe" not in second
