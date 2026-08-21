import json

import pytest
from pydantic import ValidationError

from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1


def test_spec_example_valid() -> None:
    m = CustomerProfileV1.model_validate(
        {"name": "John Smith", "email": "john@example.com", "age": 35}
    )
    assert json.loads(m.canonical_json()) == {
        "name": "John Smith",
        "email": "john@example.com",
        "age": 35,
    }


def test_age_omitted_serializes_null() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com"})
    assert json.loads(m.canonical_json())["age"] is None


def test_age_explicit_null() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": None})
    assert json.loads(m.canonical_json())["age"] is None


@pytest.mark.parametrize("name", ["a", "a" * 200])
def test_name_boundary_valid(name: str) -> None:
    m = CustomerProfileV1.model_validate({"name": name, "email": "john@example.com"})
    assert m.name == name


@pytest.mark.parametrize("name", ["", "a" * 201])
def test_name_boundary_rejected(name: str) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": name, "email": "john@example.com"})


def test_name_trimmed() -> None:
    m = CustomerProfileV1.model_validate({"name": "  John  ", "email": "john@example.com"})
    assert m.name == "John"


def test_name_whitespace_only_rejected() -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "   ", "email": "john@example.com"})


def test_name_padded_trims_to_valid() -> None:
    m = CustomerProfileV1.model_validate(
        {"name": "  " + "a" * 200 + "  ", "email": "john@example.com"}
    )
    assert m.name == "a" * 200


@pytest.mark.parametrize("value", [123, None])
def test_name_non_string_rejected(value: object) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": value, "email": "john@example.com"})


def test_name_unicode_preserved() -> None:
    m = CustomerProfileV1.model_validate({"name": "José", "email": "jose@example.com"})
    assert m.name == "José"
    assert "José" in m.canonical_json()


def test_email_surrounding_whitespace_trimmed_by_emailstr() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": " foo@bar.com "})
    assert m.email == "foo@bar.com"


def test_email_uppercase_domain_normalized() -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "FOO@BAR.COM"})
    assert m.email == "FOO@bar.com"


@pytest.mark.parametrize("email", ["foo", "@b.com"])
def test_email_invalid_rejected(email: str) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": email})


def test_email_a_at_b_rejected_matches_emailstr() -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": "a@b"})


def _make_sized_email(total: int) -> str:
    local = "a" * 64
    remaining = total - 65
    parts: list[str] = []
    rem = remaining
    while rem > 4:
        if rem - 50 - 1 <= 4:
            parts.append("b" * (rem - 4))
            break
        parts.append("b" * 50)
        rem -= 51
    domain = ".".join(parts) + ".com"
    email = local + "@" + domain
    if len(email) < total:
        extra = total - len(email)
        parts[0] += "b" * extra
        domain = ".".join(parts) + ".com"
        email = local + "@" + domain
    return email


def test_email_320_accepted() -> None:
    email = _make_sized_email(320)
    assert len(email) == 320
    m = CustomerProfileV1.model_validate({"name": "John", "email": email})
    assert len(m.email) == 320


def test_email_321_rejected() -> None:
    email = _make_sized_email(321)
    assert len(email) == 321
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": email})


def test_email_255_accepted_with_fallback() -> None:
    email = _make_sized_email(255)
    assert len(email) == 255
    m = CustomerProfileV1.model_validate({"name": "John", "email": email})
    assert len(m.email) == 255


@pytest.mark.parametrize("age", [0, 130])
def test_age_boundary_valid(age: int) -> None:
    m = CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": age})
    assert m.age == age


@pytest.mark.parametrize("age", [-1, 131])
def test_age_boundary_rejected(age: int) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": age})


@pytest.mark.parametrize("age", ["35", 35.0, True])
def test_age_strict_int_rejected(age: object) -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate({"name": "John", "email": "john@example.com", "age": age})


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CustomerProfileV1.model_validate(
            {"name": "John", "email": "john@example.com", "extra": "x"}
        )


def test_age_bool_rejected() -> None:
    with pytest.raises(ValidationError):
        CustomerProfileV1.model_validate(
            {"name": "John", "email": "john@example.com", "age": False}
        )
