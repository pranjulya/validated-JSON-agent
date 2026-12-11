"""Strict response parser for LLM structured output."""

import json
import math
from typing import Any

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.types import ValidationIssue

# Provider text is untrusted. parse_constant forces the pure-Python JSON decoder,
# which recurses once per nesting level and raises RecursionError past the
# interpreter limit. Reject oversized or too-deep payloads before json.loads.
MAX_PROVIDER_OUTPUT_BYTES = 1_048_576  # 1 MiB
MAX_JSON_NESTING_DEPTH = 64


def _reject_non_json_constant(value: str) -> None:
    """Raise on NaN/Infinity/-Infinity so they are not accepted as JSON numbers."""
    raise ValueError(f"Non-JSON constant {value!r} is not allowed")


def _parse_finite_float(value: str) -> float:
    """Raise when a JSON number overflows to a non-finite float.

    ``parse_constant`` only sees the bare tokens NaN, Infinity, and -Infinity.
    A numeric token such as ``1e309`` is decoded with ``parse_float``, and
    CPython turns an out-of-range exponent into ``inf``.
    """
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite JSON number {value!r} is not allowed")
    return number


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


def _exceeds_output_limit(text: str) -> bool:
    """Return True when provider text is larger than the byte cap."""
    if len(text) > MAX_PROVIDER_OUTPUT_BYTES:
        return True
    return len(text.encode("utf-8")) > MAX_PROVIDER_OUTPUT_BYTES


def _exceeds_nesting_depth(text: str, limit: int) -> bool:
    """Return True when object or array nesting is deeper than limit.

    The walk is iterative and ignores braces inside strings, so it cannot
    raise RecursionError on the payloads it is meant to reject.
    """
    depth = 0
    in_string = False
    escape = False
    for char in text:
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
            if depth > limit:
                return True
        elif char in "}]" and depth > 0:
            depth -= 1
    return False


def _json_parse_error(message: str, detail: str, issue_code: str) -> GatewayError:
    return GatewayError(
        code=FailureCode.JSON_PARSE_ERROR,
        message=message,
        details=[
            ValidationIssue(
                code=issue_code,
                message=detail,
                repairable=True,
                layer="PARSE",
            )
        ],
    )


class ResponseParser:
    """Parses raw text or provider payloads into exactly one JSON object with strict semantics."""

    @staticmethod
    def parse(raw_text: str | None, pre_parsed: dict[str, Any] | None = None) -> dict[str, Any]:
        """Strictly parse input into a JSON dictionary object.

        A provider payload is serialized and revalidated. ``allow_nan=False``
        rejects NaN and Infinity before they can skip the strict parser.
        """
        if pre_parsed is not None:
            try:
                raw_text = json.dumps(pre_parsed, allow_nan=False)
            except (TypeError, ValueError) as err:
                raise GatewayError(
                    code=FailureCode.JSON_PARSE_ERROR,
                    message=f"JSON parsing failed: {err}",
                    details=[
                        ValidationIssue(
                            code="MALFORMED_JSON_SYNTAX",
                            message=str(err),
                            repairable=True,
                            layer="PARSE",
                        )
                    ],
                ) from err

        if raw_text is not None and _exceeds_output_limit(raw_text):
            raise _json_parse_error(
                "Model response exceeds the maximum allowed size.",
                f"Provider output exceeds {MAX_PROVIDER_OUTPUT_BYTES} bytes.",
                "OUTPUT_TOO_LARGE",
            )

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

        if _exceeds_nesting_depth(trimmed, MAX_JSON_NESTING_DEPTH):
            raise _json_parse_error(
                "Model response exceeds the maximum JSON nesting depth.",
                f"JSON nesting depth exceeds {MAX_JSON_NESTING_DEPTH}.",
                "NESTING_TOO_DEEP",
            )

        try:
            # Python's default json.loads accepts NaN/Infinity/-Infinity, which
            # are not valid JSON. Out-of-range exponents such as 1e309 become
            # inf without calling parse_constant. A repeated object name keeps
            # the last value. Reject all of these before schema checks.
            # RecursionError is a safety net when nesting still blows the stack.
            parsed = json.loads(
                trimmed,
                parse_constant=_reject_non_json_constant,
                parse_float=_parse_finite_float,
                object_pairs_hook=_reject_duplicate_keys,
            )
        except _DuplicateKeyError as err:
            raise _json_parse_error(
                f"JSON parsing failed: duplicate object key {err.key!r}.",
                f"Object key {err.key!r} is repeated.",
                "DUPLICATE_KEY",
            ) from err
        except (json.JSONDecodeError, ValueError, RecursionError) as err:
            if isinstance(err, json.JSONDecodeError):
                message = f"JSON parsing failed at line {err.lineno}, column {err.colno}: {err.msg}"
                detail = f"Syntax error at line {err.lineno}, column {err.colno}."
            else:
                message = f"JSON parsing failed: {err}"
                detail = str(err)
            raise _json_parse_error(message, detail, "MALFORMED_JSON_SYNTAX") from err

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
