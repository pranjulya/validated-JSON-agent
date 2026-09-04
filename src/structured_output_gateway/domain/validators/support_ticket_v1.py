"""Business validator for support_ticket:v1."""

from structured_output_gateway.domain.schemas.support_ticket_v1 import (
    SupportTicketV1,
    TicketCategory,
    TicketPriority,
)
from structured_output_gateway.domain.types import ValidationIssue


class SupportTicketBusinessValidatorV1:
    """Mechanical business validator for support_ticket:v1."""

    @staticmethod
    def validate(model: SupportTicketV1, source_text: str = "") -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        if model.category == TicketCategory.SECURITY and model.priority not in (
            TicketPriority.HIGH,
            TicketPriority.URGENT,
        ):
            issues.append(
                ValidationIssue(
                    code="SECURITY_TICKET_PRIORITY_TOO_LOW",
                    path="priority",
                    message="Tickets categorized as 'security' must have 'high' or 'urgent' priority.",
                    repairable=True,
                    layer="BUSINESS",
                )
            )

        return issues
