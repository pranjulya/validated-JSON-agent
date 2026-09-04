"""Immutable versioned schema registry."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.schema_projection import SchemaProjector
from structured_output_gateway.domain.schemas import (
    CustomerProfileV1,
    InvoiceExtractionV1,
    SupportTicketV1,
)
from structured_output_gateway.domain.types import LifecycleState, SchemaKey, ValidationIssue
from structured_output_gateway.domain.validators import (
    CustomerProfileBusinessValidatorV1,
    InvoiceExtractionBusinessValidatorV1,
    SupportTicketBusinessValidatorV1,
)


class BusinessValidatorProtocol(Protocol):
    def validate(self, model: Any, source_text: str = "") -> list[ValidationIssue]: ...


@dataclass(frozen=True)
class SchemaDefinition:
    """Complete metadata and runtime definition for a schema version."""

    key: SchemaKey
    model_cls: type[BaseModel]
    title: str
    description: str
    lifecycle: LifecycleState
    public_schema: dict[str, Any]
    provider_schema: dict[str, Any]
    max_output_tokens: int
    business_validator: BusinessValidatorProtocol
    examples: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class SchemaSummary:
    """Summary of a schema and all its callable versions."""

    name: str
    versions: list[str]
    latest_version: str
    lifecycles: dict[str, str]


class SchemaRegistry:
    """Central registry of predefined, versioned schemas."""

    def __init__(self) -> None:
        self._schemas: dict[SchemaKey, SchemaDefinition] = {}

    def register(
        self,
        key: SchemaKey,
        model_cls: type[BaseModel],
        title: str,
        description: str,
        lifecycle: LifecycleState,
        business_validator: BusinessValidatorProtocol,
        max_output_tokens: int = 4000,
        examples: list[dict[str, Any]] | None = None,
    ) -> None:
        if key in self._schemas:
            raise ValueError(f"Duplicate schema registration for key '{key}'")

        public_schema = SchemaProjector.generate_public_schema(model_cls)
        provider_schema = SchemaProjector.generate_provider_schema(model_cls, key.name)

        self._schemas[key] = SchemaDefinition(
            key=key,
            model_cls=model_cls,
            title=title,
            description=description,
            lifecycle=lifecycle,
            public_schema=public_schema,
            provider_schema=provider_schema,
            max_output_tokens=max_output_tokens,
            business_validator=business_validator,
            examples=examples or [],
        )

    def resolve(self, key: SchemaKey) -> SchemaDefinition:
        """Resolve schema definition, raising GatewayError for missing or disabled schemas."""
        definition = self._schemas.get(key)
        if definition is None:
            raise GatewayError(
                code=FailureCode.SCHEMA_NOT_FOUND,
                message=f"Schema '{key.name}' version '{key.version}' was not found in registry.",
            )

        if definition.lifecycle == LifecycleState.DISABLED:
            raise GatewayError(
                code=FailureCode.SCHEMA_VERSION_DISABLED,
                message=f"Schema '{key.name}' version '{key.version}' is disabled and cannot be called.",
            )

        return definition

    def list_callable_schemas(self) -> list[SchemaSummary]:
        """List all callable (active and deprecated) schemas grouped by name."""
        grouped: dict[str, list[SchemaDefinition]] = {}
        for definition in self._schemas.values():
            if definition.lifecycle in (LifecycleState.ACTIVE, LifecycleState.DEPRECATED):
                grouped.setdefault(definition.key.name, []).append(definition)

        summaries: list[SchemaSummary] = []
        for name, defs in sorted(grouped.items()):
            # Sort versions numerically
            sorted_defs = sorted(defs, key=lambda d: d.key.version_int)
            versions = [d.key.version for d in sorted_defs]
            latest_version = versions[-1] if versions else ""
            lifecycles = {d.key.version: d.lifecycle.value for d in sorted_defs}

            summaries.append(
                SchemaSummary(
                    name=name,
                    versions=versions,
                    latest_version=latest_version,
                    lifecycles=lifecycles,
                )
            )

        return summaries


def create_default_registry() -> SchemaRegistry:
    """Instantiate and populate the authoritative V1 schema registry."""
    registry = SchemaRegistry()

    # 1. Customer Profile V1
    registry.register(
        key=SchemaKey(name="customer_profile", version="1"),
        model_cls=CustomerProfileV1,
        title="Customer Profile Extraction",
        description="Extracts normalized customer identity profiles with strict email validation and age bounds.",
        lifecycle=LifecycleState.ACTIVE,
        business_validator=CustomerProfileBusinessValidatorV1(),
        max_output_tokens=1000,
        examples=[
            {
                "input": "John Smith is 35 years old and his email is john@example.com",
                "output": {"name": "John Smith", "email": "john@example.com", "age": 35},
            }
        ],
    )

    # 2. Invoice Extraction V1
    registry.register(
        key=SchemaKey(name="invoice_extraction", version="1"),
        model_cls=InvoiceExtractionV1,
        title="Invoice Data Extraction",
        description="Extracts structured invoice headers and line items with strict Decimal arithmetic consistency.",
        lifecycle=LifecycleState.ACTIVE,
        business_validator=InvoiceExtractionBusinessValidatorV1(),
        max_output_tokens=3000,
        examples=[
            {
                "input": "Invoice INV-101 on 2026-08-14 in USD. Consulting 2 hrs @ 100.00 = 200.00. Subtotal 200.00, Tax 45.90, Total 245.90",
                "output": {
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
                },
            }
        ],
    )

    # 3. Support Ticket V1
    registry.register(
        key=SchemaKey(name="support_ticket", version="1"),
        model_cls=SupportTicketV1,
        title="Support Ticket Classification",
        description="Categorizes customer support requests into controlled categories and priorities with security escalation rules.",
        lifecycle=LifecycleState.ACTIVE,
        business_validator=SupportTicketBusinessValidatorV1(),
        max_output_tokens=1500,
        examples=[
            {
                "input": "My card was charged twice for the monthly plan.",
                "output": {
                    "title": "Duplicate charge on subscription",
                    "category": "billing",
                    "priority": "high",
                    "description": "Customer was charged twice for their monthly subscription plan.",
                },
            }
        ],
    )

    return registry
