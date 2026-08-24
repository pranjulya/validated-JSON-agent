from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

_DENYLIST = {
    "input",
    "data",
    "authorization",
    "idempotency_key",
    "idempotency-key",
    "raw_input",
    "raw_output",
    "email",
    "provider_body",
    "repair_prompt",
}


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base: dict[str, object] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "level": record.levelname.lower(),
            "event_name": getattr(record, "event_name", record.getMessage()),
            "request_id": getattr(record, "request_id", None),
            "schema_name": getattr(record, "schema_name", None),
            "schema_version": getattr(record, "schema_version", None),
            "failure_code": getattr(record, "failure_code", None),
            "retry_disposition": getattr(record, "retry_disposition", None),
        }
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key.lower() in _DENYLIST:
                    continue
                if key not in base:
                    base[key] = value
        # Drop None values for optional keys
        payload = {k: v for k, v in base.items() if v is not None}
        return json.dumps(payload, default=str)


def get_logger(name: str = "structured_output_gateway") -> logging.Logger:
    return logging.getLogger(name)
