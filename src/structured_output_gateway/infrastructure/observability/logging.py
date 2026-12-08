"""Structured, content-free JSON logging."""

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_REDACTED = "[REDACTED]"

# Attributes the logging machinery sets. They are not caller-supplied extras.
_LOG_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "id",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)

# Metadata-only fields. Every other extra value is replaced, not copied.
_ALLOWED_EXTRA_KEYS = frozenset(
    {
        "event_name",
        "request_id",
        "correlation_id",
        "client_id_hash",
        "schema_name",
        "schema_version",
        "provider_alias",
        "model_alias",
        "logical_attempt",
        "provider_call",
        "failure_code",
        "retry_disposition",
        "latency_ms",
    }
)

# Identifier that ends a secret name in `name=value` or `name: value` text.
_SENSITIVE_NAME = (
    r"(?:password|passwd|pwd|secret|token|api[_-]?key|authorization|"
    r"access[_-]?key|private[_-]?key|encryption[_-]?key|credentials?)"
)
_ASSIGNMENT_RE = re.compile(rf"(?i)\b([\w.-]*{_SENSITIVE_NAME})\b(\s*[=:]\s*)(\S+)")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+\S+")
_SK_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9_-]{4,}")


def _redact_text(value: str) -> str:
    """Strip secret assignments and bearer-token shapes from free text."""
    value = _ASSIGNMENT_RE.sub(rf"\1\2{_REDACTED}", value)
    value = _BEARER_RE.sub(f"Bearer {_REDACTED}", value)
    return _SK_KEY_RE.sub(_REDACTED, value)


def _redact_extra_value(value: Any) -> Any:
    """Keep scalars on the allowlist, still scrubbing secret shapes inside strings."""
    if isinstance(value, str):
        return _redact_text(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    return _REDACTED


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with secrets removed."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact_text(record.getMessage()),
        }

        for key, val in record.__dict__.items():
            if key in _LOG_RECORD_ATTRS:
                continue
            if key in _ALLOWED_EXTRA_KEYS:
                log_obj[key] = _redact_extra_value(val)
            else:
                log_obj[key] = _REDACTED

        if record.exc_info:
            log_obj["exception"] = _redact_text(self.formatException(record.exc_info))

        return json.dumps(log_obj)


def configure_structured_logging(level: str = "INFO") -> None:
    """Configure root logger to output structured JSON."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level.upper())

    # Remove existing handlers
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    handler = logging.StreamHandler()
    handler.setFormatter(StructuredJsonFormatter())
    root_logger.addHandler(handler)
