import json

import pytest
from pydantic import ValidationError

from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1


def test_spec_example_valid() -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "Payment failed",
            "category": "billing",
            "priority": "high",
            "description": "The customer's card was charged but the subscription remains inactive.",
        }
    )
    assert json.loads(m.canonical_json()) == {
        "title": "Payment failed",
        "category": "billing",
        "priority": "high",
        "description": "The customer's card was charged but the subscription remains inactive.",
    }


@pytest.mark.parametrize("title", ["abcde", "a" * 200])
def test_title_boundary_valid(title: str) -> None:
    m = SupportTicketV1.model_validate(
        {"title": title, "category": "billing", "priority": "low", "description": "x" * 10}
    )
    assert m.title == title


@pytest.mark.parametrize("title", ["abcd", "a" * 201])
def test_title_boundary_rejected(title: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketV1.model_validate(
            {"title": title, "category": "billing", "priority": "low", "description": "x" * 10}
        )


def test_title_trimmed() -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "  hello world  ",
            "category": "billing",
            "priority": "low",
            "description": "x" * 10,
        }
    )
    assert m.title == "hello world"


def test_title_whitespace_only_rejected() -> None:
    with pytest.raises(ValidationError):
        SupportTicketV1.model_validate(
            {"title": "     ", "category": "billing", "priority": "low", "description": "x" * 10}
        )


@pytest.mark.parametrize("desc", ["a" * 10, "a" * 4000])
def test_description_boundary_valid(desc: str) -> None:
    m = SupportTicketV1.model_validate(
        {"title": "hello world", "category": "billing", "priority": "low", "description": desc}
    )
    assert m.description == desc


@pytest.mark.parametrize("desc", ["a" * 9, "a" * 4001])
def test_description_boundary_rejected(desc: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketV1.model_validate(
            {"title": "hello world", "category": "billing", "priority": "low", "description": desc}
        )


def test_description_trimmed() -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "hello world",
            "category": "billing",
            "priority": "low",
            "description": "  hello description here  ",
        }
    )
    assert m.description == "hello description here"


@pytest.mark.parametrize("category", ["billing", "technical", "account", "security", "other"])
def test_each_category_valid(category: str) -> None:
    m = SupportTicketV1.model_validate(
        {"title": "hello world", "category": category, "priority": "low", "description": "x" * 10}
    )
    assert m.category.value == category


@pytest.mark.parametrize("category", ["Billing", "payments", "BILLING", ""])
def test_category_invalid_rejected(category: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketV1.model_validate(
            {
                "title": "hello world",
                "category": category,
                "priority": "low",
                "description": "x" * 10,
            }
        )


@pytest.mark.parametrize("priority", ["low", "medium", "high", "urgent"])
def test_each_priority_valid(priority: str) -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "hello world",
            "category": "billing",
            "priority": priority,
            "description": "x" * 10,
        }
    )
    assert m.priority.value == priority


@pytest.mark.parametrize("priority", ["HIGH", "critical", "Low", ""])
def test_priority_invalid_rejected(priority: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketV1.model_validate(
            {
                "title": "hello world",
                "category": "billing",
                "priority": priority,
                "description": "x" * 10,
            }
        )


def test_security_low_passes_schema_layering() -> None:
    m = SupportTicketV1.model_validate(
        {
            "title": "Security breach detected here",
            "category": "security",
            "priority": "low",
            "description": "This is a security issue with sufficient description length.",
        }
    )
    assert m.category.value == "security"
    assert m.priority.value == "low"


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SupportTicketV1.model_validate(
            {
                "title": "hello world",
                "category": "billing",
                "priority": "low",
                "description": "x" * 10,
                "extra": "x",
            }
        )
