from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from pydantic import ValidationError

from structured_output_gateway.domain.classifier import SchemaInvalid
from structured_output_gateway.domain.types import CanonicalModel
from structured_output_gateway.domain.validation import (
    MAX_ISSUES_PER_VALIDATION,
    MAX_MESSAGE_LENGTH,
    ValidationIssue,
)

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
                issues.append(
                    ValidationIssue(
                        code=str(details.get("type") or "value_error"),
                        path=path,
                        message=_safe_message(details, path),
                        repairable=True,
                    )
                )
            issues.sort(key=lambda issue: (issue.path, issue.code))
            raise SchemaInvalid(tuple(issues[:MAX_ISSUES_PER_VALIDATION])) from None
