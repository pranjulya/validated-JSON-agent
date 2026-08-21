from __future__ import annotations

from typing import Annotated, Any

from pydantic import BeforeValidator, Field, StrictInt

from structured_output_gateway.domain.types import CanonicalModel, Email320


def _trim(v: Any) -> Any:
    if isinstance(v, str):
        return v.strip()
    return v


TrimmedName = Annotated[
    str, BeforeValidator(_trim), Field(min_length=1, max_length=200, strict=True)
]

SCHEMA_NAME = "customer_profile"
SCHEMA_VERSION = "1"


class CustomerProfileV1(CanonicalModel):
    """Customer identity profile (v1)."""

    name: TrimmedName
    email: Email320
    age: Annotated[StrictInt | None, Field(ge=0, le=130)] = None
