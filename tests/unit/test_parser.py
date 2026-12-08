"""Unit tests for the Strict Response Parser."""

import pytest

from structured_output_gateway.application.parser import ResponseParser
from structured_output_gateway.domain.failures import FailureCode, GatewayError


def test_parse_valid_json_string() -> None:
    raw = '{"name": "Alice", "age": 25}'
    parsed = ResponseParser.parse(raw)
    assert parsed == {"name": "Alice", "age": 25}


def test_parse_markdown_wrapped_json() -> None:
    raw = '```json\n{"name": "Bob", "email": "bob@example.com"}\n```'
    parsed = ResponseParser.parse(raw)
    assert parsed == {"name": "Bob", "email": "bob@example.com"}


def test_parse_pre_parsed_dict() -> None:
    pre_parsed = {"title": "Issue", "category": "technical"}
    parsed = ResponseParser.parse(None, pre_parsed=pre_parsed)
    assert parsed == pre_parsed


def test_parse_empty_string_raises_json_error() -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse("   ")
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR


def test_parse_malformed_syntax_raises_json_error() -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse('{"name": "Alice", "age": }')
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR


def test_parse_array_root_rejected() -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse('[{"name": "Alice"}]')
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR


@pytest.mark.parametrize(
    "raw", ['{"amount": NaN}', '{"amount": Infinity}', '{"amount": -Infinity}']
)
def test_parse_rejects_non_json_constants(raw: str) -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR


@pytest.mark.parametrize(
    "raw",
    [
        '{"age": 1e309}',
        '{"age": -1e309}',
        '{"outer": {"amount": 1e309}}',
        '{"items": [1e309]}',
    ],
)
def test_parse_rejects_numbers_that_overflow_to_infinity(raw: str) -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR


def test_parse_accepts_finite_exponent() -> None:
    parsed = ResponseParser.parse('{"age": 1e2, "ratio": -1.5e-3, "big": 1e308}')
    assert parsed["age"] == 100.0
    assert parsed["ratio"] == -0.0015
    assert parsed["big"] == 1e308
