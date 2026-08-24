from __future__ import annotations

import pytest
from pydantic import BaseModel, ConfigDict

from structured_output_gateway.domain.registry import (
    Lifecycle,
    RegistryBuilder,
    RegistryBuildError,
    SchemaKey,
    SchemaNotFound,
    SchemaVersionDisabled,
    build_default_registry,
)
from structured_output_gateway.domain.schema_projection import (
    OPENAI_STRUCTURED_OUTPUT_STRICT,
    SchemaProjector,
)
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validators.customer_profile_v1 import (
    CustomerProfileV1Validator,
)


class _NonCanonical(BaseModel):
    x: str


class _ProbeModel(CanonicalModel):
    """Probe model."""

    value: str


def _valid_builder() -> RegistryBuilder:
    return RegistryBuilder()


def test_default_registry_three_active_keys() -> None:
    registry = build_default_registry()
    keys = {(d.key.name, d.key.version, d.lifecycle) for d in registry._definitions.values()}
    assert keys == {
        ("customer_profile", "1", Lifecycle.active),
        ("invoice_extraction", "1", Lifecycle.active),
        ("support_ticket", "1", Lifecycle.active),
    }


def test_default_entry_has_required_fields() -> None:
    registry = build_default_registry()
    for definition in registry._definitions.values():
        assert definition.business_validator is not None
        assert isinstance(definition.public_schema, dict)
        assert isinstance(definition.provider_schema, dict)
        assert definition.public_schema != definition.provider_schema
        assert definition.public_schema is not definition.provider_schema
        assert definition.max_output_tokens == 4000
        assert definition.owner
        assert definition.title
        assert definition.examples


def test_duplicate_key_raises() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="customer_profile",
        version="1",
        model_type=CustomerProfileV1,
        business_validator=CustomerProfileV1Validator(),
    )
    with pytest.raises(RegistryBuildError, match="duplicate"):
        builder.add(
            name="customer_profile",
            version="1",
            model_type=CustomerProfileV1,
            business_validator=CustomerProfileV1Validator(),
        )


@pytest.mark.parametrize("version", ["v1", "1.0", "01", "0", ""])
def test_bad_version_strings_raise(version: str) -> None:
    builder = RegistryBuilder()
    with pytest.raises(RegistryBuildError):
        builder.add(
            name="probe",
            version=version,
            model_type=_ProbeModel,
            business_validator=CustomerProfileV1Validator(),
        )


def test_missing_validator_raises() -> None:
    with pytest.raises(RegistryBuildError):
        RegistryBuilder().add(
            name="probe", version="1", model_type=_ProbeModel, business_validator=None
        )


def test_empty_owner_raises() -> None:
    with pytest.raises(RegistryBuildError):
        RegistryBuilder().add(
            name="probe",
            version="1",
            model_type=_ProbeModel,
            owner="  ",
            business_validator=CustomerProfileV1Validator(),
        )


def test_zero_tokens_raises() -> None:
    with pytest.raises(RegistryBuildError):
        RegistryBuilder().add(
            name="probe",
            version="1",
            model_type=_ProbeModel,
            max_output_tokens=0,
            business_validator=CustomerProfileV1Validator(),
        )


def test_non_canonical_model_raises() -> None:
    with pytest.raises(RegistryBuildError):
        RegistryBuilder().add(
            name="probe",
            version="1",
            model_type=_NonCanonical,
            business_validator=CustomerProfileV1Validator(),
        )


def test_extra_forbid_required() -> None:
    class Loose(CanonicalModel):
        model_config = ConfigDict(extra="allow")
        x: str

    assert Loose.model_config.get("extra") == "allow"
    with pytest.raises(RegistryBuildError):
        RegistryBuilder().add(
            name="probe",
            version="1",
            model_type=Loose,
            business_validator=CustomerProfileV1Validator(),
        )


def test_freeze_prevents_add() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="1",
        model_type=_ProbeModel,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    _ = registry
    with pytest.raises(RegistryBuildError):
        builder.add(
            name="probe",
            version="2",
            model_type=_ProbeModel,
            business_validator=CustomerProfileV1Validator(),
        )


def test_resolve_disabled_raises() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="1",
        model_type=_ProbeModel,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    with pytest.raises(SchemaVersionDisabled):
        registry.resolve(SchemaKey(name="probe", version="1"))


def test_resolve_unknown_raises() -> None:
    registry = build_default_registry()
    with pytest.raises(SchemaNotFound):
        registry.resolve(SchemaKey(name="unknown", version="1"))
    with pytest.raises(SchemaNotFound):
        registry.resolve(SchemaKey(name="customer_profile", version="9"))


def test_list_callable_probe_fixture() -> None:
    builder = RegistryBuilder()
    for ver, life in [
        ("1", Lifecycle.active),
        ("2", Lifecycle.deprecated),
        ("3", Lifecycle.disabled),
        ("10", Lifecycle.active),
    ]:
        builder.add(
            name="probe",
            version=ver,
            model_type=_ProbeModel,
            lifecycle=life,
            business_validator=CustomerProfileV1Validator(),
        )
    registry = builder.build()
    items = registry.list_callable()
    assert len(items) == 1
    assert items[0].name == "probe"
    assert items[0].versions == ("1", "2", "10")
    assert items[0].latest_version == "10"
    assert items[0].lifecycles == {"1": "active", "2": "deprecated", "10": "active"}


def test_name_with_only_disabled_omitted_from_list() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="ghost",
        version="1",
        model_type=_ProbeModel,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    assert registry.list_callable() == []
    with pytest.raises(SchemaVersionDisabled):
        registry.resolve(SchemaKey(name="ghost", version="1"))


def test_latest_ignores_disabled() -> None:
    builder = RegistryBuilder()
    builder.add(
        name="probe",
        version="2",
        model_type=_ProbeModel,
        lifecycle=Lifecycle.deprecated,
        business_validator=CustomerProfileV1Validator(),
    )
    builder.add(
        name="probe",
        version="10",
        model_type=_ProbeModel,
        lifecycle=Lifecycle.disabled,
        business_validator=CustomerProfileV1Validator(),
    )
    registry = builder.build()
    assert registry.list_callable()[0].latest_version == "2"
    assert registry.list_callable()[0].versions == ("2",)


def test_resolve_does_not_mutate() -> None:
    registry = build_default_registry()
    first = registry.resolve(SchemaKey(name="customer_profile", version="1"))
    second = registry.resolve(SchemaKey(name="customer_profile", version="1"))
    assert first is second
    assert registry.list_callable() == registry.list_callable()


def test_provider_schema_is_projected_copy() -> None:
    registry = build_default_registry()
    definition = registry.resolve(SchemaKey(name="customer_profile", version="1"))
    assert definition.public_schema != definition.provider_schema
    assert definition.public_schema is not definition.provider_schema
    expected = SchemaProjector.provider_schema(
        CustomerProfileV1, capability=OPENAI_STRUCTURED_OUTPUT_STRICT
    )
    assert definition.provider_schema == expected
