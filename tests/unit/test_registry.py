"""Unit tests for the Versioned Schema Registry."""

import pytest

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.registry import SchemaRegistry, create_default_registry
from structured_output_gateway.domain.schemas import CustomerProfileV1
from structured_output_gateway.domain.types import LifecycleState, SchemaKey
from structured_output_gateway.domain.validators import CustomerProfileBusinessValidatorV1


def test_default_registry_contains_v1_schemas() -> None:
    registry = create_default_registry()
    summaries = registry.list_callable_schemas()
    names = [s.name for s in summaries]

    assert "customer_profile" in names
    assert "invoice_extraction" in names
    assert "support_ticket" in names


def test_resolve_valid_schema() -> None:
    registry = create_default_registry()
    key = SchemaKey(name="customer_profile", version="1")
    definition = registry.resolve(key)

    assert definition.key == key
    assert definition.lifecycle == LifecycleState.ACTIVE
    assert definition.model_cls == CustomerProfileV1


def test_resolve_missing_schema_raises_not_found() -> None:
    registry = create_default_registry()
    key = SchemaKey(name="non_existent_schema", version="1")

    with pytest.raises(GatewayError) as exc_info:
        registry.resolve(key)
    assert exc_info.value.code == FailureCode.SCHEMA_NOT_FOUND


def test_disabled_schema_raises_disabled_error() -> None:
    registry = SchemaRegistry()
    key = SchemaKey(name="test_schema", version="1")
    registry.register(
        key=key,
        model_cls=CustomerProfileV1,
        title="Test",
        description="Test description",
        lifecycle=LifecycleState.DISABLED,
        business_validator=CustomerProfileBusinessValidatorV1(),
    )

    with pytest.raises(GatewayError) as exc_info:
        registry.resolve(key)
    assert exc_info.value.code == FailureCode.SCHEMA_VERSION_DISABLED
