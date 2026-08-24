from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from pydantic import ValidationError

from structured_output_gateway.domain.classifier import SchemaInvalid
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validation import (
    MAX_ISSUES_PER_VALIDATION,
    MAX_MESSAGE_LENGTH,
    SchemaRepairIssue,
)

_TYPE_TO_SCHEMA_CODE: dict[str, str] = {
    "missing": "SCHEMA_REQUIRED_FIELD_MISSING",
    "extra_forbidden": "SCHEMA_ADDITIONAL_PROPERTY_FORBIDDEN",
    "int_type": "SCHEMA_TYPE_MISMATCH",
    "int_parsing": "SCHEMA_TYPE_MISMATCH",
    "float_type": "SCHEMA_TYPE_MISMATCH",
    "float_parsing": "SCHEMA_TYPE_MISMATCH",
    "bool_type": "SCHEMA_TYPE_MISMATCH",
    "bool_parsing": "SCHEMA_TYPE_MISMATCH",
    "string_type": "SCHEMA_TYPE_MISMATCH",
    "string_too_short": "SCHEMA_CONSTRAINT_VIOLATION",
    "string_too_long": "SCHEMA_CONSTRAINT_VIOLATION",
    "value_error": "SCHEMA_CONSTRAINT_VIOLATION",
    "enum": "SCHEMA_CONSTRAINT_VIOLATION",
    "literal_error": "SCHEMA_CONSTRAINT_VIOLATION",
    "date_from_datetime_parsing": "SCHEMA_CONSTRAINT_VIOLATION",
    "time_delta_parsing": "SCHEMA_CONSTRAINT_VIOLATION",
    "url_parsing": "SCHEMA_FORMAT_INVALID",
    "email": "SCHEMA_FORMAT_INVALID",
}

_NUMERIC_CTX_KEYS = ("max_length", "min_length", "gt", "ge", "lt", "le")


def _dot_path(loc: tuple[Any, ...]) -> str:
    parts: list[str] = []
    for index, item in enumerate(loc):
        if isinstance(item, int):
            parts.append(str(item))
            continue
        text = str(item)
        if index == 0 and text[:1].isupper() and text.isidentifier():
            continue
        parts.append(text)
    return ".".join(parts)


def _safe_message(error: Mapping[str, Any], path: str) -> str:
    err_type = str(error.get("type") or "value_error")
    ctx = error.get("ctx")
    extras: list[str] = []
    if isinstance(ctx, dict):
        for key in _NUMERIC_CTX_KEYS:
            value = ctx.get(key)
            if isinstance(value, (int, float)):
                extras.append(f"{key}={value}")
    suffix = f" ({', '.join(extras)})" if extras else ""
    message = f"{path}: {err_type}{suffix}"
    if len(message) > MAX_MESSAGE_LENGTH:
        return message[:MAX_MESSAGE_LENGTH]
    return message


class SchemaValidator:
    @staticmethod
    def validate(obj: dict[str, Any], model_type: type[CanonicalModel]) -> CanonicalModel:
        try:
            return model_type.model_validate(obj)
        except ValidationError as exc:
            raw_errors = exc.errors()
            if not raw_errors:
                raise RuntimeError("pydantic ValidationError with no errors") from exc
            issues = []
            for error in raw_errors:
                details = cast(Mapping[str, Any], error)
                path = _dot_path(tuple(details.get("loc") or ()))
                mapped = _TYPE_TO_SCHEMA_CODE.get(
                    str(details.get("type") or "value_error"), "SCHEMA_CONSTRAINT_VIOLATION"
                )
            issues.append(
                SchemaRepairIssue(
                    code=mapped,  # type: ignore[arg-type]
                    path=path or "root",
                    message=_safe_message(details, path),
                )
            )
            issues.sort(key=lambda issue: (issue.path, issue.code))
            raise SchemaInvalid(tuple(issues[:MAX_ISSUES_PER_VALIDATION])) from None
