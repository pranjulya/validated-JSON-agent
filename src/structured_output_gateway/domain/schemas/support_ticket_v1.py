"""Schema definition for support_ticket:v1."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TicketCategory(StrEnum):
    """Supported ticket categories."""

    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    SECURITY = "security"
    OTHER = "other"


class TicketPriority(StrEnum):
    """Supported ticket priority levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class SupportTicketV1(BaseModel):
    """Support ticket classification model v1."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        ...,
        min_length=5,
        max_length=200,
        description="Concise summary title of the support request",
    )
    category: TicketCategory = Field(
        ...,
        description="Assigned category for the ticket",
    )
    priority: TicketPriority = Field(
        ...,
        description="Assigned priority for the ticket",
    )
    description: str = Field(
        ...,
        min_length=10,
        max_length=4000,
        description="Detailed description of the customer issue",
    )
