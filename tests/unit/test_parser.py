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


def test_parse_deeply_nested_json_raises_json_error() -> None:
    # Past the interpreter recursion limit. Must be a validation error, not RecursionError.
    raw = '{"a":' * 20_000 + "1" + "}" * 20_000
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR
    assert exc_info.value.details[0].code == "NESTING_TOO_DEEP"


def test_parse_accepts_json_at_nesting_limit() -> None:
    raw = '{"a":' * 64 + "1" + "}" * 64
    parsed = ResponseParser.parse(raw)
    assert isinstance(parsed, dict)


def test_parse_rejects_nesting_past_depth_limit() -> None:
    raw = '{"a":' * 65 + "1" + "}" * 65
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR
    assert exc_info.value.details[0].code == "NESTING_TOO_DEEP"


def test_parse_does_not_count_braces_inside_strings() -> None:
    raw = '{"note": "' + ("{" * 80) + '"}'
    assert ResponseParser.parse(raw) == {"note": "{" * 80}


def test_parse_rejects_output_larger_than_one_mebibyte() -> None:
    raw = '{"n":"' + ("x" * (1024 * 1024)) + '"}'
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR
    assert exc_info.value.details[0].code == "OUTPUT_TOO_LARGE"


def test_parse_maps_recursion_error_to_json_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> object:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr("structured_output_gateway.application.parser.json.loads", _boom)
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse('{"a": 1}')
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


@pytest.mark.parametrize(
    "raw",
    [
        '{"name":"Ann","email":"bad@x.com","email":"a@b.co","age":200,"age":30}',
        '{"outer":{"age":1,"age":2}}',
        '{"items":[{"id":1,"id":2}]}',
    ],
)
def test_parse_rejects_duplicate_object_keys(raw: str) -> None:
    with pytest.raises(GatewayError) as exc_info:
        ResponseParser.parse(raw)
    assert exc_info.value.code == FailureCode.JSON_PARSE_ERROR
    assert exc_info.value.details[0].code == "DUPLICATE_KEY"
