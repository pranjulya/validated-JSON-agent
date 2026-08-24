from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from openai import OpenAI

from structured_output_gateway.domain.schema_projection import (
    GATEWAY_SCHEMA_NAME_KEY,
    OPENAI_STRUCTURED_OUTPUT_STRICT,
    SchemaProjector,
)
from structured_output_gateway.domain.schemas.customer_profile_v1 import CustomerProfileV1
from structured_output_gateway.domain.schemas.invoice_extraction_v1 import InvoiceExtractionV1
from structured_output_gateway.infrastructure.providers.openai_compatible import (
    OpenAICompatibleProvider,
)
from structured_output_gateway.ports.provider import (
    ProviderError,
    ProviderErrorKind,
    ProviderRequest,
)


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "") -> None:
        self.status_code = status_code
        super().__init__(message)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.error: BaseException | None = None
        self.response: Any = SimpleNamespace(
            id="chatcmpl-1",
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content='{"name":"A"}',
                        refusal=None,
                        parsed={"name": "A"},
                    ),
                )
            ],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=4),
        )
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


def _request(**overrides: Any) -> ProviderRequest:
    values: dict[str, Any] = {
        "messages": ({"role": "user", "content": "data"},),
        "json_schema": {"type": "object"},
        "schema_name": "customer_profile_v1",
        "model_alias": "default",
        "max_output_tokens": 4000,
        "deadline": datetime.now(UTC) + timedelta(seconds=60),
        "temperature": 0.0,
    }
    values.update(overrides)
    return ProviderRequest(**values)


def _provider(client: FakeClient | None = None) -> tuple[OpenAICompatibleProvider, FakeClient]:
    fake = client or FakeClient()
    return OpenAICompatibleProvider(fake, {"default": "gpt-4o-mini"}), fake


def test_happy_path_maps_payload_usage_and_id() -> None:
    provider, fake = _provider()
    outcome = provider.generate(_request())
    assert not isinstance(outcome, ProviderError)
    assert outcome.refused is False
    assert outcome.payload == {"name": "A"}
    assert outcome.text == '{"name":"A"}'
    assert outcome.usage.input_tokens == 11
    assert outcome.usage.output_tokens == 4
    assert outcome.provider_request_id == "chatcmpl-1"
    assert fake.calls[0]["temperature"] == 0
    assert fake.calls[0]["response_format"]["type"] == "json_schema"
    assert fake.calls[0]["response_format"]["json_schema"]["strict"] is True
    assert fake.calls[0]["response_format"]["json_schema"]["name"] == "customer_profile_v1"


def test_real_sdk_can_serialize_and_send_frozen_provider_schema() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-real-boundary",
                "object": "chat.completion",
                "created": 0,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"name":"A"}'},
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = OpenAI(
        api_key="test-key",
        base_url="https://provider.invalid/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    provider = OpenAICompatibleProvider(client, {"default": "gpt-4o-mini"})
    projected = SchemaProjector.provider_schema(
        CustomerProfileV1, capability=OPENAI_STRUCTURED_OUTPUT_STRICT
    )

    outcome = provider.generate(_request(json_schema=projected))

    assert not isinstance(outcome, ProviderError)
    assert len(requests) == 1
    body = json.loads(requests[0].content)
    sent_schema = body["response_format"]["json_schema"]["schema"]
    assert sent_schema["properties"]["name"]["type"] == "string"
    assert sent_schema["required"] == ["name", "email", "age"]


def test_refusal_is_provider_error() -> None:
    client = FakeClient()
    client.response.choices[0].message.refusal = "I cannot help with that"
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.refusal
    assert outcome.detail == "refusal"
    assert "{" not in (outcome.detail or "")


def test_content_filter_is_content_policy() -> None:
    client = FakeClient()
    client.response.choices[0].finish_reason = "content_filter"
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.content_policy


@pytest.mark.parametrize(
    ("status", "kind", "detail"),
    [
        (401, ProviderErrorKind.auth, "http_401"),
        (429, ProviderErrorKind.rate_limit, "http_429"),
        (400, ProviderErrorKind.bad_request, "http_400"),
        (503, ProviderErrorKind.unavailable, "http_503"),
    ],
)
def test_http_status_maps_by_code_not_message(
    status: int, kind: ProviderErrorKind, detail: str
) -> None:
    client = FakeClient()
    client.error = _StatusError(status, "timeout unavailable rate limit")
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is kind
    assert outcome.detail == detail


def test_auth_error_message_containing_timeout_stays_auth() -> None:
    client = FakeClient()
    client.error = _StatusError(401, "timeout")
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.auth


def test_timeout_type_maps_to_timeout() -> None:
    client = FakeClient()
    client.error = TimeoutError("late")
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.timeout


def test_overdue_deadline_does_not_call_client() -> None:
    provider, fake = _provider()
    outcome = provider.generate(_request(deadline=datetime.now(UTC) - timedelta(seconds=1)))
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.timeout
    assert fake.calls == []


def test_nonzero_temperature_raises_without_calling() -> None:
    provider, fake = _provider()
    with pytest.raises(ValueError, match="temperature"):
        provider.generate(_request(temperature=0.2))
    assert fake.calls == []


def test_unknown_alias_is_bad_request_without_calling() -> None:
    provider, fake = _provider()
    outcome = provider.generate(_request(model_alias="nope"))
    assert isinstance(outcome, ProviderError)
    assert outcome.kind is ProviderErrorKind.bad_request
    assert fake.calls == []


def test_create_kwargs_use_projected_schema_without_format_or_pattern() -> None:
    customer = SchemaProjector.provider_schema(
        CustomerProfileV1, capability=OPENAI_STRUCTURED_OUTPUT_STRICT
    )
    invoice = SchemaProjector.provider_schema(
        InvoiceExtractionV1, capability=OPENAI_STRUCTURED_OUTPUT_STRICT
    )
    provider, fake = _provider()
    provider.generate(_request(json_schema=customer, schema_name="customer_profile_v1"))
    envelope = fake.calls[0]["response_format"]["json_schema"]
    sent = envelope["schema"]
    assert envelope["name"] == "customer_profile_v1"
    assert sent[GATEWAY_SCHEMA_NAME_KEY] == "customer_profile_v1"
    assert "format" not in sent["properties"]["email"]
    json.dumps(fake.calls[0]["messages"])
    json.dumps(sent)
    fake.calls.clear()
    provider.generate(_request(json_schema=invoice, schema_name="invoice_extraction_v1"))
    envelope = fake.calls[0]["response_format"]["json_schema"]
    sent = envelope["schema"]
    assert envelope["name"] == "invoice_extraction_v1"
    assert "pattern" not in sent["properties"]["total"]


def test_detail_never_contains_json_body_or_key_material() -> None:
    client = FakeClient()
    client.error = _StatusError(401, '{"error":"nope"} sk-live-secret')
    provider, _fake = _provider(client)
    outcome = provider.generate(_request())
    assert isinstance(outcome, ProviderError)
    assert "{" not in (outcome.detail or "")
    assert "sk-" not in (outcome.detail or "")
    assert "live-secret" not in (outcome.detail or "")
