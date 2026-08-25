from __future__ import annotations

import json
from pathlib import Path

import pytest

from structured_output_gateway.application.pipeline import run_pipeline
from structured_output_gateway.domain.classifier import BusinessInvalid, SchemaInvalid
from structured_output_gateway.domain.parsing import ParseFailed
from structured_output_gateway.domain.registry import SchemaKey, build_default_registry
from tests.eval.helpers import (
    GOLDEN_ROOT,
    SCHEMAS,
    RepeatProvider,
    auth,
    eval_client,
    load_golden_cases,
    success_from_case,
)

CASES = load_golden_cases()


def test_at_least_ten_source_goldens_per_schema() -> None:
    for schema in SCHEMAS:
        files = list((GOLDEN_ROOT / schema).glob("*.json"))
        assert len(files) >= 10, f"{schema} has {len(files)} goldens"


@pytest.mark.parametrize("path,case", CASES, ids=[p.stem for p, _ in CASES])
def test_golden_source_case(path: Path, case: dict) -> None:
    assert case["schema_name"] == path.parent.name
    assert case["schema_version"] == "1"
    assert case["input"].strip()
    assert case["expect_layer"] in {"pass", "repairable", "non_repairable", "n/a"}
    registry = build_default_registry()
    definition = registry.resolve(
        SchemaKey(name=case["schema_name"], version=case["schema_version"])
    )
    outcome = success_from_case(case)

    if case["expect_layer"] == "pass":
        result = run_pipeline(outcome, definition, case["input"])
        data = json.loads(result.canonical_json)
        _assert_invariants(case, data)
        client = eval_client(RepeatProvider(outcome))
        resp = client.post(
            "/v1/generations",
            headers=auth(),
            json={
                "schema_name": case["schema_name"],
                "schema_version": case["schema_version"],
                "input": case["input"],
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "success"
        _assert_invariants(case, body["data"])
        return

    expected = case.get("expected")
    with pytest.raises((ParseFailed, SchemaInvalid, BusinessInvalid)) as raised:
        run_pipeline(outcome, definition, case["input"])
    if expected == "parse_fail":
        assert isinstance(raised.value, ParseFailed)
    elif expected == "schema_fail":
        assert isinstance(raised.value, SchemaInvalid)
    elif expected == "business_fail":
        assert isinstance(raised.value, BusinessInvalid)

    client = eval_client(RepeatProvider(outcome))
    resp = client.post(
        "/v1/generations",
        headers=auth(),
        json={
            "schema_name": case["schema_name"],
            "schema_version": case["schema_version"],
            "input": case["input"],
        },
    )
    assert resp.status_code == 422, resp.text
    code = resp.json()["error"]["code"]
    if case["expect_layer"] == "repairable":
        assert code == "VALIDATION_RETRY_EXHAUSTED"
    else:
        assert code in {"BUSINESS_VALIDATION_ERROR", "VALIDATION_RETRY_EXHAUSTED"}


def _assert_invariants(case: dict, data: dict) -> None:
    schema = case["schema_name"]
    if schema == "customer_profile":
        assert isinstance(data["name"], str) and data["name"].strip()
        assert "@" in data["email"]
        assert data["age"] is None or isinstance(data["age"], int)
        assert "role" not in data
    elif schema == "invoice_extraction":
        assert data["currency"].isupper() and len(data["currency"]) == 3
        assert data["line_items"]
        assert data["total"] == _money_add(data["subtotal"], data["tax"])
    elif schema == "support_ticket":
        assert len(data["title"]) >= 5
        if data["category"] == "security":
            assert data["priority"] in {"high", "urgent"}


def _money_add(a: str, b: str) -> str:
    from decimal import Decimal

    from structured_output_gateway.domain.types import quantize_money

    return format(quantize_money(Decimal(a) + Decimal(b)), "f")


def test_phase1_schema_fixtures_are_not_source_goldens() -> None:
    fixture_dir = Path("tests/fixtures/examples")
    source_ids = {case["id"] for _, case in CASES}
    for path in fixture_dir.rglob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert "input" not in payload or "schema_name" not in payload
        assert path.stem not in source_ids
