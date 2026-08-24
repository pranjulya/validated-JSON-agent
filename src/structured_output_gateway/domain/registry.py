from __future__ import annotations

import enum
import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from structured_output_gateway.domain.schema_projection import (
    OPENAI_STRUCTURED_OUTPUT_STRICT,
    SchemaProjector,
)
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validators.customer_profile_v1 import (
    CustomerProfileV1Validator,
)
from structured_output_gateway.domain.validators.invoice_extraction_v1 import (
    InvoiceExtractionV1Validator,
)
from structured_output_gateway.domain.validators.support_ticket_v1 import (
    SupportTicketV1Validator,
)

_VERSION_RE = re.compile(r"^[1-9][0-9]*$")
_DEFAULT_MAX_TOKENS = 4000
_DEFAULT_OWNER = "platform"


class Lifecycle(enum.StrEnum):
    active = "active"
    deprecated = "deprecated"
    disabled = "disabled"


class SchemaNotFound(LookupError):
    pass


class SchemaVersionDisabled(LookupError):
    pass


class RegistryBuildError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SchemaKey:
    name: str
    version: str

    def __post_init__(self) -> None:
        if not self.name or not self.version:
            raise RegistryBuildError("SchemaKey requires non-empty name and version")
        if _VERSION_RE.fullmatch(self.version) is None:
            raise RegistryBuildError(f"invalid version string {self.version!r}")


@dataclass(frozen=True, slots=True)
class PromptPolicy:
    schema_key: SchemaKey
    task_line: str = ""
    constraints_block: str = ""
    invention_line: str = ""


@dataclass(frozen=True)
class SchemaMetadata:
    name: str
    versions: tuple[str, ...]
    latest_version: str
    lifecycles: dict[str, str]


@dataclass(frozen=True)
class SchemaDefinition:
    key: SchemaKey
    model_type: type[CanonicalModel]
    lifecycle: Lifecycle
    owner: str
    max_output_tokens: int
    business_validator: Any
    public_schema: Mapping[str, Any]
    provider_schema: Mapping[str, Any]
    prompt_policy: PromptPolicy
    title: str
    description: str
    examples: tuple[Mapping[str, Any], ...]


_CANONICAL_EXAMPLES: dict[tuple[str, str], tuple[Mapping[str, Any], ...]] = {
    ("customer_profile", "1"): ({"name": "John Smith", "email": "john@example.com", "age": 35},),
    ("invoice_extraction", "1"): (
        {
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
    ),
    ("support_ticket", "1"): (
        {
            "title": "Payment failed",
            "category": "billing",
            "priority": "high",
            "description": "The customer's card was charged but the subscription remains inactive.",
        },
    ),
}


def _title(model: type[BaseModel]) -> str:
    cfg = getattr(model, "model_config", {})
    raw = cfg.get("title") if isinstance(cfg, dict) else None
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    doc = (getattr(model, "__doc__", None) or "").strip()
    if doc:
        return doc.splitlines()[0].strip()
    return model.__name__


def _description(model: type[BaseModel]) -> str:
    doc = (getattr(model, "__doc__", None) or "").strip()
    if doc and "\n" in doc:
        rest = "\n".join(doc.splitlines()[1:]).strip()
        if rest:
            return rest
    if doc:
        lines = [line.strip() for line in doc.splitlines() if line.strip()]
        if len(lines) > 1:
            return " ".join(lines[1:])
        return doc
    return ""


class SchemaRegistry:
    def __init__(self, definitions: Mapping[SchemaKey, SchemaDefinition]) -> None:
        self._definitions: dict[SchemaKey, SchemaDefinition] = dict(definitions)
        self._frozen = True

    def resolve(self, key: SchemaKey) -> SchemaDefinition:
        definition = self._definitions.get(key)
        if definition is None:
            msg = f"schema {key.name}:{key.version} not found"
            raise SchemaNotFound(msg)
        if definition.lifecycle is Lifecycle.disabled:
            msg = f"schema {key.name}:{key.version} disabled"
            raise SchemaVersionDisabled(msg)
        return definition

    def list_callable(self) -> list[SchemaMetadata]:
        grouped: dict[str, list[SchemaDefinition]] = {}
        for definition in self._definitions.values():
            if definition.lifecycle is Lifecycle.disabled:
                continue
            grouped.setdefault(definition.key.name, []).append(definition)
        result: list[SchemaMetadata] = []
        for name in sorted(grouped):
            items = grouped[name]
            versions = tuple(sorted((item.key.version for item in items), key=lambda v: int(v)))
            latest = str(max(int(v) for v in versions))
            lifecycles = {item.key.version: item.lifecycle.value for item in items}
            result.append(
                SchemaMetadata(
                    name=name, versions=versions, latest_version=latest, lifecycles=lifecycles
                )
            )
        return result


class RegistryBuilder:
    def __init__(self) -> None:
        self._entries: dict[SchemaKey, SchemaDefinition] = {}
        self._frozen = False

    def add(
        self,
        *,
        name: str,
        version: str,
        model_type: type[BaseModel],
        lifecycle: Lifecycle = Lifecycle.active,
        owner: str = _DEFAULT_OWNER,
        max_output_tokens: int = _DEFAULT_MAX_TOKENS,
        business_validator: Any | None = None,
        title: str | None = None,
        description: str | None = None,
        examples: tuple[Mapping[str, Any], ...] | None = None,
    ) -> RegistryBuilder:
        if self._frozen:
            msg = "registry builder is frozen"
            raise RegistryBuildError(msg)
        key = SchemaKey(name=name, version=version)
        if key in self._entries:
            raise RegistryBuildError(f"duplicate SchemaKey {key}")
        if not isinstance(lifecycle, Lifecycle):
            raise RegistryBuildError("lifecycle must be a Lifecycle")
        if not owner or not owner.strip():
            raise RegistryBuildError("owner must be non-empty")
        if not isinstance(max_output_tokens, int) or max_output_tokens < 1:
            raise RegistryBuildError("max_output_tokens must be >= 1")
        if business_validator is None:
            raise RegistryBuildError("business_validator is required")
        if not isinstance(model_type, type) or not issubclass(model_type, CanonicalModel):
            raise RegistryBuildError("model_type must subclass CanonicalModel (extra=forbid)")
        if model_type.model_config.get("extra") != "forbid":
            raise RegistryBuildError("model_type must have extra=forbid")
        try:
            public_schema: Mapping[str, Any] = SchemaProjector.public_schema(model_type)
            provider_schema: Mapping[str, Any] = SchemaProjector.provider_schema(
                model_type,
                capability=OPENAI_STRUCTURED_OUTPUT_STRICT,
            )
        except Exception as exc:
            raise RegistryBuildError(f"projector failed for {key}: {exc}") from exc
        prompt_policy: PromptPolicy
        try:
            from structured_output_gateway.domain.prompt_templates import policy_for as _policy_for

            _template = _policy_for(name, version)
            prompt_policy = PromptPolicy(
                schema_key=key,
                task_line=_template["task_line"],
                constraints_block=_template["constraints_block"],
                invention_line=_template["invention_line"],
            )
        except KeyError:
            prompt_policy = PromptPolicy(schema_key=key)
        resolved_title = title if title is not None else _title(model_type)
        resolved_description = description if description is not None else _description(model_type)
        resolved_examples = (
            examples if examples is not None else _CANONICAL_EXAMPLES.get((name, version), ())
        )
        definition = SchemaDefinition(
            key=key,
            model_type=model_type,
            lifecycle=lifecycle,
            owner=owner.strip(),
            max_output_tokens=max_output_tokens,
            business_validator=business_validator,
            public_schema=deepcopy(public_schema),
            provider_schema=deepcopy(provider_schema),
            prompt_policy=prompt_policy,
            title=resolved_title,
            description=resolved_description,
            examples=tuple(deepcopy(dict(item)) for item in resolved_examples),
        )
        self._entries[key] = definition
        return self

    def build(self) -> SchemaRegistry:
        self._frozen = True
        return SchemaRegistry(dict(self._entries))


def build_default_registry() -> SchemaRegistry:
    builder = RegistryBuilder()
    builder.add(
        name="customer_profile",
        version="1",
        model_type=CustomerProfileV1,
        lifecycle=Lifecycle.active,
        business_validator=CustomerProfileV1Validator(),
    )
    builder.add(
        name="invoice_extraction",
        version="1",
        model_type=InvoiceExtractionV1,
        lifecycle=Lifecycle.active,
        business_validator=InvoiceExtractionV1Validator(),
    )
    builder.add(
        name="support_ticket",
        version="1",
        model_type=SupportTicketV1,
        lifecycle=Lifecycle.active,
        business_validator=SupportTicketV1Validator(),
    )
    return builder.build()
