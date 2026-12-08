"""Strict response parser for LLM structured output."""

import json
from typing import Any

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.types import ValidationIssue


def _reject_non_json_constant(value: str) -> None:
    """Raise on NaN/Infinity/-Infinity so they are not accepted as JSON numbers."""
    raise ValueError(f"Non-JSON constant {value!r} is not allowed")


class _DuplicateKeyError(ValueError):
    """One JSON object repeated a member name."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Duplicate object key {key!r}")


def _reject_duplicate_keys(pairs: list[tuple[Any, Any]]) -> dict[Any, Any]:
    """Reject a repeated name in this object. Nested objects are checked the same way."""
    obj: dict[Any, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKeyError(key if isinstance(key, str) else str(key))
        obj[key] = value
    return obj


class ResponseParser:
    """Parses raw text or provider payloads into exactly one JSON object with strict semantics."""

    @staticmethod
    def parse(raw_text: str | None, pre_parsed: dict[str, Any] | None = None) -> dict[str, Any]:
        """Strictly parse input into a JSON dictionary object."""
        if pre_parsed is not None and isinstance(pre_parsed, dict):
            return pre_parsed

        if raw_text is None or not raw_text.strip():
            raise GatewayError(
                code=FailureCode.JSON_PARSE_ERROR,
                message="Model returned empty or whitespace-only response.",
                details=[
                    ValidationIssue(
                        code="EMPTY_OUTPUT",
                        message="Provider output is empty.",
                        repairable=True,
                        layer="PARSE",
                    )
                ],
            )

        trimmed = raw_text.strip()

        # Reject common markdown prose wrappers that aren't pure JSON
        if trimmed.startswith("```json"):
            trimmed = trimmed[7:]
            if trimmed.endswith("```"):
                trimmed = trimmed[:-3]
            trimmed = trimmed.strip()
        elif trimmed.startswith("```"):
            trimmed = trimmed[3:]
            if trimmed.endswith("```"):
                trimmed = trimmed[:-3]
            trimmed = trimmed.strip()

        try:
            # Python's default json.loads accepts NaN/Infinity/-Infinity, which
            # are not valid JSON, and keeps the last value for a repeated name.
            # Reject both so parsing stays RFC 8259-strict, before schema checks.
            parsed = json.loads(
                trimmed,
                parse_constant=_reject_non_json_constant,
                object_pairs_hook=_reject_duplicate_keys,
            )
        except _DuplicateKeyError as err:
            raise GatewayError(
                code=FailureCode.JSON_PARSE_ERROR,
                message=f"JSON parsing failed: duplicate object key {err.key!r}.",
                details=[
                    ValidationIssue(
                        code="DUPLICATE_KEY",
                        message=f"Object key {err.key!r} is repeated.",
                        repairable=True,
                        layer="PARSE",
                    )
                ],
            ) from err
        except (json.JSONDecodeError, ValueError) as err:
            if isinstance(err, json.JSONDecodeError):
                message = f"JSON parsing failed at line {err.lineno}, column {err.colno}: {err.msg}"
                detail = f"Syntax error at line {err.lineno}, column {err.colno}."
            else:
                message = f"JSON parsing failed: {err}"
                detail = str(err)
            raise GatewayError(
                code=FailureCode.JSON_PARSE_ERROR,
                message=message,
                details=[
                    ValidationIssue(
                        code="MALFORMED_JSON_SYNTAX",
                        message=detail,
                        repairable=True,
                        layer="PARSE",
                    )
                ],
            ) from err

        if not isinstance(parsed, dict):
            raise GatewayError(
                code=FailureCode.JSON_PARSE_ERROR,
                message="Output root must be a JSON object (dictionary), not a list or scalar value.",
                details=[
                    ValidationIssue(
                        code="INVALID_ROOT_TYPE",
                        message=f"Expected JSON object root, got {type(parsed).__name__}.",
                        repairable=True,
                        layer="PARSE",
                    )
                ],
            )

        return parsed
