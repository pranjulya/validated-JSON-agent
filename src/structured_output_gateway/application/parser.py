"""Strict response parser for LLM structured output."""

import json
import math
from typing import Any

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.types import ValidationIssue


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
            # are not valid JSON. Out-of-range exponents such as 1e309 become
            # inf without calling parse_constant. Reject both.
            parsed = json.loads(
                trimmed,
                parse_constant=_reject_non_json_constant,
                parse_float=_parse_finite_float,
            )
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
