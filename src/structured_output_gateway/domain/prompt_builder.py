from __future__ import annotations

import enum
from dataclasses import dataclass

from structured_output_gateway.domain.parse_utils import ParseLocation
from structured_output_gateway.domain.prompt_templates import (
    FORBID_LINE,
    REPAIR_COMPLETE_LINE,
    TRUST_LINE,
)
from structured_output_gateway.domain.registry import SchemaDefinition
from structured_output_gateway.domain.validation import ValidationIssue

_MAX_PRIOR_BYTES = 8192


class FailureKind(enum.StrEnum):
    parse = "parse"
    schema = "schema"
    business = "business"


@dataclass(frozen=True, slots=True)
class Prompt:
    system: str
    user: str


def escape_untrusted(text: str) -> str:
    return (
        text.replace("<source>", "<<source>>")
        .replace("</source>", "<<source>>")
        .replace("<prior_output>", "<<prior_output>>")
        .replace("</prior_output>", "<<prior_output>>")
    )


def _truncate_utf8(text: str, byte_limit: int) -> tuple[str, int, bool]:
    encoded = text.encode("utf-8")
    original = len(encoded)
    if original <= byte_limit:
        return text, original, False
    truncated = encoded[:byte_limit]
    while True:
        try:
            decoded = truncated.decode("utf-8")
            break
        except UnicodeDecodeError:
            truncated = truncated[:-1]
    return decoded, original, True


def _system_for(definition: SchemaDefinition) -> str:
    policy = definition.prompt_policy
    return "\n\n".join(
        [
            policy.task_line,
            policy.constraints_block,
            policy.invention_line,
            TRUST_LINE,
            FORBID_LINE,
        ]
    )


def _wrap_source(source_input: str) -> str:
    return f"<source>\n{escape_untrusted(source_input)}\n</source>"


def _wrap_prior(prior_output: str, byte_limit: int = _MAX_PRIOR_BYTES) -> tuple[str, str | None]:
    text, original, truncated = _truncate_utf8(prior_output, byte_limit)
    escaped = escape_untrusted(text)
    block = f"<prior_output>\n{escaped}\n</prior_output>"
    note: str | None
    if truncated:
        note = f"[prior output truncated to {byte_limit} bytes of {original}]"
    else:
        note = None
    return block, note


def _format_issues(issues: tuple[object, ...]) -> str:
    capped = sorted(issues, key=lambda issue: (issue.path, issue.code))[:20]  # type: ignore[attr-defined]
    lines = [f"{issue.path} :: {issue.code} — {issue.message}" for issue in capped]  # type: ignore[attr-defined]
    return "\n".join(lines)


def _validate_business_repairable(issues: tuple[ValidationIssue, ...]) -> None:
    for issue in issues:
        if not issue.repairable:
            msg = f"business issue {issue.code!r} at {issue.path!r} is not repairable"
            raise ValueError(msg)


class PromptBuilder:
    max_prior_bytes: int = _MAX_PRIOR_BYTES

    @staticmethod
    def initial(definition: SchemaDefinition, source_input: str) -> Prompt:
        system = _system_for(definition)
        user = _wrap_source(source_input)
        return Prompt(system=system, user=user)

    @staticmethod
    def repair(
        definition: SchemaDefinition,
        source_input: str,
        prior_output: str,
        *,
        kind: FailureKind,
        issues: tuple[object, ...] = (),
        parse_message: str | ParseLocation | None = None,
        max_prior_bytes: int | None = None,
    ) -> Prompt:
        limit = max_prior_bytes if max_prior_bytes is not None else PromptBuilder.max_prior_bytes
        system = _system_for(definition)
        prior_block, note = _wrap_prior(prior_output, byte_limit=limit)
        if note is not None:
            system = f"{system}\n\n{note}"
        parts: list[str] = [_wrap_source(source_input), prior_block]
        if kind is FailureKind.parse:
            if parse_message is None:
                location: ParseLocation = ParseLocation("invalid JSON")
            elif isinstance(parse_message, ParseLocation):
                location = parse_message
            elif isinstance(parse_message, str):
                location = ParseLocation(parse_message if parse_message.strip() else "invalid JSON")
            else:
                location = ParseLocation(str(parse_message))
            parts.append(f"Parse failed at: {location.value}")
        elif kind is FailureKind.schema:
            parts.append(f"Schema issues:\n{_format_issues(issues)}")
        elif kind is FailureKind.business:
            _validate_business_repairable(issues)  # type: ignore[arg-type]
            parts.append(f"Business issues:\n{_format_issues(issues)}")
        parts.append(REPAIR_COMPLETE_LINE)
        parts.append(TRUST_LINE)
        user = "\n\n".join(parts)
        return Prompt(system=system, user=user)
