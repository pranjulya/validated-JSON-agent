from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import islice
from typing import Final, Literal, Protocol, TypeVar

from structured_output_gateway.domain.types import CanonicalModel

MAX_BUSINESS_ISSUES = 20
MAX_ISSUE_MESSAGE_LENGTH = 256

# Backward-compatible names used by the existing validator package.
MAX_ISSUES_PER_VALIDATION = MAX_BUSINESS_ISSUES
MAX_MESSAGE_LENGTH = MAX_ISSUE_MESSAGE_LENGTH

type IssueCode = Literal[
    "INVOICE_LINE_TOTAL_MISMATCH",
    "INVOICE_SUBTOTAL_MISMATCH",
    "INVOICE_TOTAL_MISMATCH",
    "SECURITY_TICKET_PRIORITY_TOO_LOW",
]

INVOICE_LINE_TOTAL_MISMATCH: Final = "INVOICE_LINE_TOTAL_MISMATCH"
INVOICE_SUBTOTAL_MISMATCH: Final = "INVOICE_SUBTOTAL_MISMATCH"
INVOICE_TOTAL_MISMATCH: Final = "INVOICE_TOTAL_MISMATCH"
SECURITY_TICKET_PRIORITY_TOO_LOW: Final = "SECURITY_TICKET_PRIORITY_TOO_LOW"

_ALLOWED_ISSUE_CODES = frozenset(
    {
        INVOICE_LINE_TOTAL_MISMATCH,
        INVOICE_SUBTOTAL_MISMATCH,
        INVOICE_TOTAL_MISMATCH,
        SECURITY_TICKET_PRIORITY_TOO_LOW,
    }
)

FORBIDDEN_V1_CODES = frozenset(
    {
        "CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE",
        "URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE",
    }
)

# Schema repair codes are intentionally not in the business allowlist; they share
# the same envelope cap and message bound but have distinct semantics.
_SCHEMA_BUSINESS_OVERLAP: frozenset[str] = frozenset(
    {
        "INVOICE_LINE_TOTAL_MISMATCH",
        "INVOICE_SUBTOTAL_MISMATCH",
        "INVOICE_TOTAL_MISMATCH",
        "SECURITY_TICKET_PRIORITY_TOO_LOW",
        "SCHEMA_REQUIRED_FIELD_MISSING",
        "SCHEMA_TYPE_MISMATCH",
        "SCHEMA_FORMAT_INVALID",
        "SCHEMA_CONSTRAINT_VIOLATION",
        "SCHEMA_ADDITIONAL_PROPERTY_FORBIDDEN",
    }
)


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: IssueCode
    path: str
    message: str
    repairable: bool

    def __post_init__(self) -> None:
        if self.code not in _ALLOWED_ISSUE_CODES:
            msg = f"issue code {self.code!r} is not in the allowlist"
            raise ValueError(msg)
        if len(self.message) > MAX_ISSUE_MESSAGE_LENGTH:
            msg = f"issue message must be at most {MAX_ISSUE_MESSAGE_LENGTH} characters"
            raise ValueError(msg)


type SchemaIssueCode = Literal[
    "SCHEMA_REQUIRED_FIELD_MISSING",
    "SCHEMA_TYPE_MISMATCH",
    "SCHEMA_FORMAT_INVALID",
    "SCHEMA_CONSTRAINT_VIOLATION",
    "SCHEMA_ADDITIONAL_PROPERTY_FORBIDDEN",
]

_ALLOWED_SCHEMA_CODES: frozenset[str] = frozenset(
    {
        "SCHEMA_REQUIRED_FIELD_MISSING",
        "SCHEMA_TYPE_MISMATCH",
        "SCHEMA_FORMAT_INVALID",
        "SCHEMA_CONSTRAINT_VIOLATION",
        "SCHEMA_ADDITIONAL_PROPERTY_FORBIDDEN",
    }
)


@dataclass(frozen=True, slots=True)
class SchemaRepairIssue:
    code: SchemaIssueCode
    path: str
    message: str
    repairable: bool = True

    def __post_init__(self) -> None:
        if self.code not in _ALLOWED_SCHEMA_CODES:
            msg = f"schema issue code {self.code!r} is not in the allowlist"
            raise ValueError(msg)
        if len(self.message) > MAX_ISSUE_MESSAGE_LENGTH:
            msg = f"issue message must be at most {MAX_ISSUE_MESSAGE_LENGTH} characters"
            raise ValueError(msg)


def make_issue(
    *,
    code: IssueCode,
    path: str,
    message: str,
    repairable: bool = True,
) -> ValidationIssue:
    return ValidationIssue(
        code=code,
        path=path,
        message=message,
        repairable=repairable,
    )


def cap_issues(issues: Iterable[ValidationIssue]) -> tuple[ValidationIssue, ...]:
    return tuple(islice(issues, MAX_BUSINESS_ISSUES))


TContract = TypeVar("TContract", bound=CanonicalModel, contravariant=True)


class BusinessValidator(Protocol[TContract]):
    def validate(self, model: TContract, source_input: str) -> tuple[ValidationIssue, ...]: ...
