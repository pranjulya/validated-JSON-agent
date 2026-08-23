from __future__ import annotations

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.validation import ValidationIssue


class CustomerProfileV1Validator:
    """No-op mechanical validator: all V1 rules for this schema live in the model itself."""

    def validate(self, model: CustomerProfileV1, source_input: str) -> tuple[ValidationIssue, ...]:
        return ()
