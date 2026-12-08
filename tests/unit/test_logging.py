"""Regression tests for content-free JSON log redaction."""

import io
import json
import logging

from structured_output_gateway.infrastructure.observability.logging import StructuredJsonFormatter

_MESSAGE = "Authorization Bearer sk-gateway-demo-key-12345"
_EXCEPTION = "db password=postgres host=db"

# Secrets the formatter currently copies into the JSON line.
_LEAKED_SECRETS = (
    "sk-gateway-demo-key-12345",
    "super-secret-token",
    "sk-live-provider-secret",
    "raw-input-should-not-leak",
    "db-password-should-not-leak",
    "aes-key-should-not-leak",
    "legacy-denylist-secret",
    "secret-prompt-body",
    "sk-other-auth-value",
    "raw-input-body",
    "raw-output-body",
    "password=postgres",
)

_REDACTED_EXTRA_KEYS = (
    "token",
    "openai_api_key",
    "input_text",
    "password",
    "idempotency_encryption_key",
    "api_key",
    "prompt",
    "authorization",
    "raw_input",
    "raw_output",
)


def test_json_formatter_redacts_secrets_in_message_extras_and_exception() -> None:
    """Message, exception text, and non-allowlisted extras must not keep secrets."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(StructuredJsonFormatter())
    logger = logging.getLogger("test.structured_redaction")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.ERROR)

    try:
        raise RuntimeError(_EXCEPTION)
    except RuntimeError:
        logger.exception(
            _MESSAGE,
            extra={
                "token": "super-secret-token",
                "openai_api_key": "sk-live-provider-secret",
                "input_text": "raw-input-should-not-leak",
                "password": "db-password-should-not-leak",
                "idempotency_encryption_key": "aes-key-should-not-leak",
                "api_key": "legacy-denylist-secret",
                "prompt": "secret-prompt-body",
                "authorization": "Bearer sk-other-auth-value",
                "raw_input": "raw-input-body",
                "raw_output": "raw-output-body",
                "request_id": "req_abc123",
                "schema_name": "customer_profile",
                "schema_version": "1",
                "failure_code": "PROVIDER_UNAVAILABLE",
                "latency_ms": 15,
            },
        )

    rendered = stream.getvalue()
    payload = json.loads(rendered)

    for secret in _LEAKED_SECRETS:
        assert secret not in rendered

    assert payload["message"] == "Authorization Bearer [REDACTED]"
    assert "password=postgres" not in payload["exception"]
    assert "postgres" not in payload["exception"]
    assert "RuntimeError" in payload["exception"]
    assert "host=db" in payload["exception"]

    for key in _REDACTED_EXTRA_KEYS:
        assert payload[key] == "[REDACTED]"

    assert payload["level"] == "ERROR"
    assert payload["logger"] == "test.structured_redaction"
    assert payload["request_id"] == "req_abc123"
    assert payload["schema_name"] == "customer_profile"
    assert payload["schema_version"] == "1"
    assert payload["failure_code"] == "PROVIDER_UNAVAILABLE"
    assert payload["latency_ms"] == 15
