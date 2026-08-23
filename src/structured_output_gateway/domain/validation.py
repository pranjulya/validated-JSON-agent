from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

MAX_ISSUES_PER_VALIDATION = 20
MAX_MESSAGE_LENGTH = 256

FORBIDDEN_V1_CODES = frozenset(
    {
        "CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE",
        "URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE",
    }
)


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    path: str
    message: str
    repairable: bool


TContract = TypeVar("TContract", bound=BaseModel, contravariant=True)


class BusinessValidator(Protocol[TContract]):
    def validate(self, model: TContract, source_input: str) -> tuple[ValidationIssue, ...]:
        """Return every mechanical business issue; empty tuple means pass."""
        ...
