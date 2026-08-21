import json
import pathlib

import pytest

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1

FIXTURE_MAP: dict[str, type] = {
    "customer_profile": CustomerProfileV1,
    "invoice_extraction": InvoiceExtractionV1,
    "support_ticket": SupportTicketV1,
}


def _fixture_files() -> list[tuple[str, pathlib.Path]]:
    result: list[tuple[str, pathlib.Path]] = []
    base = pathlib.Path("tests/fixtures/examples")
    for schema_name in FIXTURE_MAP:
        for path in (base / schema_name).glob("*.json"):
            result.append((schema_name, path))
    return result


@pytest.mark.parametrize("schema_name,path", _fixture_files())
def test_fixture_validates_and_round_trips(schema_name: str, path: pathlib.Path) -> None:
    model_cls = FIXTURE_MAP[schema_name]
    raw = json.loads(path.read_text())
    m = model_cls.model_validate(raw)
    canonical = m.canonical_json()
    parsed = json.loads(canonical)
    m2 = model_cls.model_validate(parsed)
    assert m2.canonical_json() == canonical
