"""Domain schema models package."""

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import (
    InvoiceExtractionV1,
    InvoiceLineItemV1,
)
from structured_output_gateway.domain.schemas.support_ticket_v1 import (
    SupportTicketV1,
    TicketCategory,
    TicketPriority,
)

__all__ = [
    "CustomerProfileV1",
    "InvoiceExtractionV1",
    "InvoiceLineItemV1",
    "SupportTicketV1",
    "TicketCategory",
    "TicketPriority",
]
