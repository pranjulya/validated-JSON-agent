from __future__ import annotations

import enum
from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from structured_output_gateway.domain.types import CanonicalModel


def _trim(v: Any) -> Any:
    if isinstance(v, str):
        return v.strip()
    return v


TrimmedTitle = Annotated[
    str, BeforeValidator(_trim), Field(min_length=5, max_length=200, strict=True)
]
TrimmedDescription = Annotated[
    str, BeforeValidator(_trim), Field(min_length=10, max_length=4000, strict=True)
]

SCHEMA_NAME = "support_ticket"
SCHEMA_VERSION = "1"


class TicketCategory(enum.StrEnum):
    billing = "billing"
    technical = "technical"
    account = "account"
    security = "security"
    other = "other"


class TicketPriority(enum.StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    urgent = "urgent"


class SupportTicketV1(CanonicalModel):
    """Support ticket record (v1)."""

    title: TrimmedTitle
    category: TicketCategory
    priority: TicketPriority
    description: TrimmedDescription
