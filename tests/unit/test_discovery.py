from __future__ import annotations

import pytest

from structured_output_gateway.application.discovery import (
    get_schema_version,
    list_callable_schemas,
)
from structured_output_gateway.domain.registry import (
    Lifecycle,
    RegistryBuilder,
    SchemaNotFound,
    SchemaVersionDisabled,
    build_default_registry,
)
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validators.customer_profile_v1 import (
    CustomerProfileV1Validator,
)


class _Probe(CanonicalModel):
    """Probe."""

    value: str


def test_list_default_three_schemas() -> None:
    registry = build_default_registry()
    items = list_callable_schemas(registry)
    assert len(items) == 3
    names = [item["name"] for item in items]
    assert names == sorted(names)
    for item in items:
        assert item["versions"] == ["1"]
        assert item["latest_version"] == "1"
        assert item["lifecycles"] == {"1": "active"}


def test_detail_contains_public_schema_and_example_no_internals() -> None:
    registry = build_default_registry()
    data = get_schema_version(registry, "customer_profile", "1")
    assert data["name"] == "customer_profile"
    assert data["version"] == "1"
    assert data["lifecycle"] == "active"
    assert isinstance(data["json_schema"], dict)
    assert "additionalProperties" in data["json_schema"]
    assert isinstance(data["examples"], list) and len(data["examples"]) == 1
    assert data["examples"][0]["name"] == "John Smith"
    assert "provider_schema" not in data
    assert "validator" not in data
    assert "prompt" not in data


def test_detail_disabled_raises() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="1",
        model_type=_Probe,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    with pytest.raises(SchemaVersionDisabled):
        get_schema_version(registry, "probe", "1")


def test_detail_unknown_raises() -> None:
    registry = build_default_registry()
    with pytest.raises(SchemaNotFound):
        get_schema_version(registry, "unknown", "1")
    with pytest.raises(SchemaNotFound):
        get_schema_version(registry, "customer_profile", "9")


def test_detail_mutation_does_not_leak() -> None:
    registry = build_default_registry()
    first = get_schema_version(registry, "customer_profile", "1")
    first["json_schema"]["__probe"] = "x"
    second = get_schema_version(registry, "customer_profile", "1")
    assert "__probe" not in second["json_schema"]
