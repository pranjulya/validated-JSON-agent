from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, cast

from structured_output_gateway.ports.provider import ProviderSuccess

_MAX_REASON = 128


class ParseFailed(Exception):
    def __init__(self, reason: str = "json_parse_error", position: int | None = None) -> None:
        clipped = reason if len(reason) <= _MAX_REASON else reason[:_MAX_REASON]
        self.reason = clipped
        self.position = position
        super().__init__(clipped)


def _reject_constant(_value: str) -> None:
    raise ParseFailed(reason="non_finite_number")


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    return value


def _loads_object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text, parse_constant=_reject_constant)
    except ParseFailed:
        raise
    except json.JSONDecodeError as exc:
        raise ParseFailed(reason="invalid_json", position=exc.pos) from None
    except ValueError:
        raise ParseFailed(reason="invalid_json") from None
    if not isinstance(value, dict):
        raise ParseFailed(reason="root_must_be_object")
    return cast(dict[str, Any], value)


class ResponseParser:
    @staticmethod
    def parse(success: ProviderSuccess) -> dict[str, Any]:
        if success.refused:
            raise ValueError("refused ProviderSuccess must not enter the parser")
        if success.payload is not None:
            if not isinstance(success.payload, Mapping):
                raise ParseFailed(reason="payload_not_object")
            try:
                dumped = json.dumps(_jsonable(success.payload), allow_nan=False)
            except (TypeError, ValueError):
                raise ParseFailed(reason="payload_not_json") from None
            return _loads_object(dumped)
        text = success.text
        if text is None or text.strip() == "":
            raise ParseFailed(reason="empty_output")
        return _loads_object(text)
