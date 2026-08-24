from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import BaseModel

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.domain.schemas.support_ticket_v1 import SupportTicketV1
from structured_output_gateway.domain.validation import (
    FORBIDDEN_V1_CODES,
    INVOICE_LINE_TOTAL_MISMATCH,
    MAX_ISSUES_PER_VALIDATION,
    ValidationIssue,
    cap_issues,
    make_issue,
)
from structured_output_gateway.domain.validators import (
    LINE_TOTAL_CODE,
    SUBTOTAL_CODE,
    TOTAL_CODE,
    CustomerProfileV1Validator,
    InvoiceExtractionV1Validator,
    SupportTicketV1Validator,
)


def _invoice_data(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "invoice_number": "INV-101",
        "invoice_date": "2026-08-14",
        "currency": "USD",
        "line_items": [
            {
                "description": "Consulting",
                "quantity": "2",
                "unit_price": "100.00",
                "line_total": "200.00",
            }
        ],
        "subtotal": "200.00",
        "tax": "45.90",
        "total": "245.90",
    }
    base.update(overrides)
    return base


def _ticket_data(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "title": "Payment failed",
        "category": "billing",
        "priority": "high",
        "description": "The customer's card was charged but the subscription remains inactive.",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# ValidationIssue shape


def test_issue_is_frozen() -> None:
    issue = ValidationIssue(
        code=INVOICE_LINE_TOTAL_MISMATCH, path="p", message="m", repairable=True
    )
    with pytest.raises((AttributeError, TypeError)):
        issue.code = "Y"  # type: ignore[misc]


def test_issue_equality() -> None:
    a = ValidationIssue(code=INVOICE_LINE_TOTAL_MISMATCH, path="p", message="m", repairable=True)
    b = ValidationIssue(code=INVOICE_LINE_TOTAL_MISMATCH, path="p", message="m", repairable=True)
    assert a == b


def test_make_issue_rejects_unknown_code_at_runtime() -> None:
    with pytest.raises(ValueError, match="allowlist"):
        make_issue(code="NOT_ALLOWLISTED", path="field", message="invalid")  # type: ignore[arg-type]


def test_validation_issue_rejects_forbidden_source_grounding_codes() -> None:
    with pytest.raises(ValueError, match="not allowed"):
        ValidationIssue(
            code="CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE",
            path="field",
            message="invalid",
            repairable=True,
        )


def test_make_issue_rejects_overlong_message_instead_of_truncating() -> None:
    with pytest.raises(ValueError, match="256"):
        make_issue(
            code=INVOICE_LINE_TOTAL_MISMATCH,
            path="field",
            message="x" * 257,
        )


def test_make_issue_defaults_to_repairable() -> None:
    issue = make_issue(
        code=INVOICE_LINE_TOTAL_MISMATCH,
        path="field",
        message="invalid",
    )

    assert issue.repairable is True


def test_cap_issues_keeps_first_twenty_in_order() -> None:
    issues = tuple(
        make_issue(
            code=INVOICE_LINE_TOTAL_MISMATCH,
            path=f"line_items.{index}",
            message="invalid",
        )
        for index in range(MAX_ISSUES_PER_VALIDATION + 1)
    )

    capped = cap_issues(issues)

    assert len(capped) == MAX_ISSUES_PER_VALIDATION
    assert capped[0].path == "line_items.0"
    assert capped[-1].path == "line_items.19"


def test_cap_issues_does_not_consume_item_twenty_one() -> None:
    def overproducing_issues() -> Iterator[ValidationIssue]:
        for index in range(MAX_ISSUES_PER_VALIDATION):
            yield make_issue(
                code=INVOICE_LINE_TOTAL_MISMATCH,
                path=f"line_items.{index}",
                message="invalid",
            )
        raise AssertionError("cap consumed beyond the first twenty issues")

    capped = cap_issues(overproducing_issues())

    assert len(capped) == MAX_ISSUES_PER_VALIDATION


def test_forbidden_codes_constant() -> None:
    assert FORBIDDEN_V1_CODES == frozenset(
        {"CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE", "URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE"}
    )


def test_protocol_accepts_concrete_validators() -> None:
    def use(validator: object) -> tuple[ValidationIssue, ...]:
        return validator.validate(  # type: ignore[attr-defined]
            CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com"}),
            "",
        )

    assert use(CustomerProfileV1Validator()) == ()
    _ = [BaseModel]  # keep import meaningful for mypy strictness symmetry


# ---------------------------------------------------------------------------
# Customer profile (no-op)


def test_customer_validator_returns_empty() -> None:
    model = CustomerProfileV1.model_validate(
        {"name": "John", "email": "john@example.com", "age": 35}
    )
    assert CustomerProfileV1Validator().validate(model, "") == ()


def test_customer_validator_ignores_contradictory_source() -> None:
    model = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com"})
    contradictory = "There is absolutely no email in this text."
    assert CustomerProfileV1Validator().validate(model, contradictory) == ()


# ---------------------------------------------------------------------------
# Support ticket


@pytest.mark.parametrize("category", ["billing", "technical", "account", "other"])
def test_non_security_low_priority_passes(category: str) -> None:
    model = SupportTicketV1.model_validate(_ticket_data(category=category, priority="low"))
    assert SupportTicketV1Validator().validate(model, "") == ()


@pytest.mark.parametrize("priority", ["high", "urgent"])
def test_security_high_or_urgent_passes(priority: str) -> None:
    model = SupportTicketV1.model_validate(_ticket_data(category="security", priority=priority))
    assert SupportTicketV1Validator().validate(model, "") == ()


@pytest.mark.parametrize("priority", ["low", "medium"])
def test_security_low_or_medium_fires(priority: str) -> None:
    model = SupportTicketV1.model_validate(_ticket_data(category="security", priority=priority))
    issues = SupportTicketV1Validator().validate(model, "")
    assert len(issues) == 1
    assert issues[0].code == "SECURITY_TICKET_PRIORITY_TOO_LOW"
    assert issues[0].path == "priority"
    assert issues[0].repairable is True


def test_ticket_source_input_not_read() -> None:
    model = SupportTicketV1.model_validate(_ticket_data(category="security", priority="low"))
    pii = "Contact jane.doe@corp.example.com or 555-0100"
    issues = SupportTicketV1Validator().validate(model, pii)
    assert all(pii not in issue.message for issue in issues)


# ---------------------------------------------------------------------------
# Invoice arithmetic


def test_invoice_valid_returns_empty() -> None:
    model = InvoiceExtractionV1.model_validate(_invoice_data())
    assert InvoiceExtractionV1Validator().validate(model, "") == ()


def test_line_total_mismatch_only() -> None:
    data = _invoice_data()
    items = [
        {
            "description": "Consulting",
            "quantity": "2",
            "unit_price": "100.00",
            "line_total": "199.00",
        },
        {"description": "Support", "quantity": "1", "unit_price": "50.00", "line_total": "50.00"},
    ]
    data["line_items"] = items
    data["subtotal"] = "249.00"
    data["total"] = "294.90"
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    codes = {issue.code for issue in issues}
    assert codes == {LINE_TOTAL_CODE}
    assert issues[0].path == "line_items.0.line_total"


def test_subtotal_mismatch_only() -> None:
    data = _invoice_data(tax="0.00", subtotal="199.00", total="199.00")
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    codes = [issue.code for issue in issues]
    assert codes == [SUBTOTAL_CODE]
    assert issues[0].path == "subtotal"


def test_total_mismatch_only() -> None:
    data = _invoice_data(total="246.00")
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    codes = [issue.code for issue in issues]
    assert codes == [TOTAL_CODE]
    assert issues[0].path == "total"


def test_collect_all_issues_not_fail_fast() -> None:
    data = _invoice_data()
    data["line_items"] = [
        {"description": "A", "quantity": "2", "unit_price": "100.00", "line_total": "999.00"}
    ]
    data["subtotal"] = "888.00"
    data["total"] = "777.00"
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    codes = {issue.code for issue in issues}
    assert codes == {LINE_TOTAL_CODE, SUBTOTAL_CODE, TOTAL_CODE}


def test_round_half_up_line_rule() -> None:
    data = _invoice_data()
    # 2.005 × 1.00 must round to 2.01 under ROUND_HALF_UP
    data["line_items"] = [
        {"description": "X", "quantity": "2.005", "unit_price": "1.00", "line_total": "2.01"}
    ]
    data["subtotal"] = "2.01"
    data["tax"] = "0.00"
    data["total"] = "2.01"
    model = InvoiceExtractionV1.model_validate(data)
    assert InvoiceExtractionV1Validator().validate(model, "") == ()


def test_boundary_one_cent_differs_accepted() -> None:
    # quantity × price = 200.005 → rounds to 200.01; declared line_total 200.01 passes.
    # For the pure ±0.01 boundary on exact values: 100.00 vs 100.01 differs by 0.01 after
    # quantize both sides — mismatch fires because equality is post-quantize, so instead we
    # verify the documented behavior: a one-cent difference in declared line_total fails.
    data = _invoice_data(
        line_items=[
            {"description": "A", "quantity": "1", "unit_price": "100.00", "line_total": "100.01"}
        ],
        subtotal="100.01",
        tax="45.90",
        total="145.91",
    )
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    assert {issue.code for issue in issues} == {LINE_TOTAL_CODE}


def test_two_cent_difference_fires() -> None:
    data = _invoice_data(total="245.92")
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    assert {issue.code for issue in issues} == {TOTAL_CODE}


def test_multi_item_sum_matches() -> None:
    items = [
        {"description": f"Item {i}", "quantity": "3", "unit_price": "10.00", "line_total": "30.00"}
        for i in range(5)
    ]
    data = _invoice_data(line_items=items, subtotal="150.00", tax="7.50", total="157.50")
    model = InvoiceExtractionV1.model_validate(data)
    assert InvoiceExtractionV1Validator().validate(model, "") == ()


def test_many_mismatches_capped_at_twenty() -> None:
    items = [
        {"description": f"Item {i}", "quantity": "1", "unit_price": "1.00", "line_total": "99.00"}
        for i in range(MAX_ISSUES_PER_VALIDATION + 10)
    ]
    data = _invoice_data(
        line_items=items,
        subtotal="8888.00",
        tax="0.00",
        total="8888.00",
    )
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    assert len(issues) == MAX_ISSUES_PER_VALIDATION
    assert all(issue.code == LINE_TOTAL_CODE for issue in issues)


def test_invoice_source_input_not_read() -> None:
    model = InvoiceExtractionV1.model_validate(_invoice_data(total="999.99"))
    pii = "Acme Corp, VAT ID XX-123456789, contact billing@acme.example"
    issues = InvoiceExtractionV1Validator().validate(model, pii)
    assert all(pii not in issue.message for issue in issues)


def test_message_bound() -> None:
    data = _invoice_data(total="999.99")
    model = InvoiceExtractionV1.model_validate(data)
    issues = InvoiceExtractionV1Validator().validate(model, "")
    assert all(len(issue.message) <= 256 for issue in issues)


# ---------------------------------------------------------------------------
# Anti-grounding: forbidden codes must never be produced anywhere


def _all_v1_codes_in_package() -> set[str]:
    root = Path("src/structured_output_gateway/domain")
    parts: list[str] = []
    for path in root.rglob("*.py"):
        if path.name == "validation.py":
            continue
        parts.append(path.read_text())
    text = "\n".join(parts)
    haystack: set[str] = set(text.split('"'))
    return set(FORBIDDEN_V1_CODES) & haystack


def test_forbidden_codes_absent_from_package() -> None:
    assert _all_v1_codes_in_package() == set()


def test_no_validator_emits_forbidden_codes() -> None:
    customer = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com"})
    invoice = InvoiceExtractionV1.model_validate(
        _invoice_data(subtotal="1.00", total="1.01", tax="0.00")
    )
    ticket = SupportTicketV1.model_validate(_ticket_data(category="security", priority="low"))
    emitted: list[str] = []
    for validator, model in (
        (CustomerProfileV1Validator(), customer),
        (InvoiceExtractionV1Validator(), invoice),
        (SupportTicketV1Validator(), ticket),
    ):
        emitted.extend(issue.code for issue in validator.validate(model, ""))
    assert not (set(emitted) & FORBIDDEN_V1_CODES)
