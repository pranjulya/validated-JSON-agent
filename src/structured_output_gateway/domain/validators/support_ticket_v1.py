from __future__ import annotations

from structured_output_gateway.domain.schemas.support_ticket_v1 import (
    SupportTicketV1,
    TicketPriority,
)
from structured_output_gateway.domain.validation import (
    SECURITY_TICKET_PRIORITY_TOO_LOW,
    ValidationIssue,
    make_issue,
)

_ALLOWED = (TicketPriority.high, TicketPriority.urgent)


class SupportTicketV1Validator:
    def validate(self, model: SupportTicketV1, source_input: str) -> tuple[ValidationIssue, ...]:
        if model.category.value != "security" or model.priority in _ALLOWED:
            return ()
        message = f"security tickets must have priority high or urgent; got {model.priority.value}"
        return (
            make_issue(
                code=SECURITY_TICKET_PRIORITY_TOO_LOW,
                path="priority",
                message=message,
            ),
        )
