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
    "pre_parsed",
    [
        pytest.param({"age": True, "x": float("nan")}, id="nan"),
        pytest.param({"amount": float("inf")}, id="infinity"),
        pytest.param({"amount": float("-inf")}, id="-infinity"),
        pytest.param({"outer": {"amount": float("nan")}}, id="nested-nan"),
        pytest.param({"items": {1, 2}}, id="set"),
    ],
)
def test_parse_pre_parsed_rejects_non_json_values(pre_parsed: dict[str, object]) -> None:
    """A provider parsed_json payload must be revalidated by the strict parser."""
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse("not json", pre_parsed=pre_parsed)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR
