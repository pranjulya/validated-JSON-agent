from __future__ import annotations

from datetime import date

import pytest

from structured_output_gateway.domain.parsing import ParseFailed, ResponseParser
from structured_output_gateway.ports.provider import ProviderSuccess, Usage


def _success(**kwargs: object) -> ProviderSuccess:
    values: dict[str, object] = {
        "payload": None,
        "text": None,
        "usage": Usage(),
        "provider_request_id": None,
        "finish_reason": "stop",
        "refused": False,
    }
    values.update(kwargs)
    return ProviderSuccess(**values)  # type: ignore[arg-type]


def test_payload_object_is_json_round_tripped() -> None:
    parsed = ResponseParser.parse(_success(payload={"name": "A", "email": "a@b.co", "age": None}))
    assert parsed == {"name": "A", "email": "a@b.co", "age": None}


def test_text_object_parses() -> None:
    parsed = ResponseParser.parse(_success(text='{"name":"A","email":"a@b.co","age":null}'))
    assert parsed["name"] == "A"


def test_payload_wins_over_invalid_text() -> None:
    parsed = ResponseParser.parse(_success(payload={"ok": True}, text="not-json"))
    assert parsed == {"ok": True}


def test_empty_content_fails() -> None:
    with pytest.raises(ParseFailed, match="empty_output"):
        ResponseParser.parse(_success())
    with pytest.raises(ParseFailed, match="empty_output"):
        ResponseParser.parse(_success(text="   "))


@pytest.mark.parametrize(
    "text",
    ["[]", "1", '"x"', "true", "null", "```json\n{}\n```", "Here: {\n}\n", "{}{}", '{"a": NaN}'],
)
def test_non_object_and_heuristic_inputs_fail(text: str) -> None:
    with pytest.raises(ParseFailed):
        ResponseParser.parse(_success(text=text))


def test_truncated_json_fails_without_document() -> None:
    with pytest.raises(ParseFailed) as exc_info:
        ResponseParser.parse(_success(text='{"name":'))
    assert "name" not in exc_info.value.reason
    assert '{"' not in exc_info.value.reason
    assert exc_info.value.position is not None


def test_whitespace_around_object_is_valid_json() -> None:
    parsed = ResponseParser.parse(_success(text='  {\n  "a": 1\n}  '))
    assert parsed == {"a": 1}


def test_payload_datetime_is_not_json() -> None:
    with pytest.raises(ParseFailed, match="payload_not_json"):
        ResponseParser.parse(_success(payload={"when": date(2026, 8, 24)}))


def test_payload_tuple_is_not_json() -> None:
    with pytest.raises(ParseFailed, match="payload_not_json"):
        ResponseParser.parse(_success(payload={"items": (1, 2)}))


def test_payload_non_string_key_is_not_json() -> None:
    with pytest.raises(ParseFailed, match="non_string_key"):
        ResponseParser.parse(_success(payload={1: "value"}))  # type: ignore[dict-item]


def test_text_bytes_are_rejected() -> None:
    with pytest.raises(ParseFailed, match="text_not_string"):
        ResponseParser.parse(_success(text=b"{}"))  # type: ignore[arg-type]


def test_payload_list_array_is_json() -> None:
    parsed = ResponseParser.parse(_success(payload={"items": [1, 2]}))
    assert parsed == {"items": [1, 2]}


def test_refused_success_is_programmer_error() -> None:
    with pytest.raises(ValueError, match="refused"):
        ResponseParser.parse(_success(refused=True, text="{}"))
