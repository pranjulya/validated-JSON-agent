"""Business validator for customer_profile:v1."""

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.types import ValidationIssue


class CustomerProfileBusinessValidatorV1:
    """Mechanical business validator for customer_profile:v1."""

    @staticmethod
    def validate(model: CustomerProfileV1, source_text: str = "") -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        if not model.name or not model.name.strip():
            issues.append(
                ValidationIssue(
                    code="CUSTOMER_NAME_EMPTY",
                    path="name",
                    message="Customer name must be non-empty after trimming.",
                    repairable=True,
                    layer="BUSINESS",
                )
            )
        return issues
