"""Strict response parser for LLM structured output."""

import json
from typing import Any

from structured_output_gateway.domain.failures import FailureCode, GatewayError
from structured_output_gateway.domain.types import ValidationIssue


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
            parsed = json.loads(trimmed)
        except json.JSONDecodeError as err:
            raise GatewayError(
                code=FailureCode.JSON_PARSE_ERROR,
                message=f"JSON parsing failed at line {err.lineno}, column {err.colno}: {err.msg}",
                details=[
                    ValidationIssue(
                        code="MALFORMED_JSON_SYNTAX",
                        message=f"Syntax error at line {err.lineno}, column {err.colno}.",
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
