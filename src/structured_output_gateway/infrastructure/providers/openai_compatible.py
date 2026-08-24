from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Protocol, cast

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    RateLimitError,
)

from structured_output_gateway.domain.schema_projection import GATEWAY_SCHEMA_NAME_KEY
from structured_output_gateway.ports.provider import (
    ProviderError,
    ProviderErrorKind,
    ProviderOutcome,
    ProviderRequest,
    ProviderSuccess,
    Usage,
    to_json_data,
)

_SCHEMA_NAME_RE = re.compile(r"[^A-Za-z0-9_-]")
_MAX_DETAIL = 64


class OpenAICompletions(Protocol):
    def create(self, **kwargs: Any) -> Any: ...


class OpenAIChat(Protocol):
    @property
    def completions(self) -> OpenAICompletions: ...


class OpenAIClient(Protocol):
    @property
    def chat(self) -> OpenAIChat: ...


def _clip_detail(detail: str) -> str:
    if len(detail) <= _MAX_DETAIL:
        return detail
    return detail[:_MAX_DETAIL]


def _schema_name(schema: Mapping[str, Any]) -> str:
    title = schema.get("title")
    if isinstance(title, str) and title.strip():
        cleaned = _SCHEMA_NAME_RE.sub("", title.strip())
        return cleaned or "gateway_schema"
    return "gateway_schema"


def _map_status(status: int) -> ProviderError:
    if status == 401:
        return ProviderError(ProviderErrorKind.auth, detail="http_401")
    if status in {400, 404, 409, 422}:
        return ProviderError(ProviderErrorKind.bad_request, detail=f"http_{status}")
    if status == 429:
        return ProviderError(ProviderErrorKind.rate_limit, detail="http_429")
    if status in {408, 504}:
        return ProviderError(ProviderErrorKind.timeout, detail=f"http_{status}")
    if status >= 500:
        return ProviderError(ProviderErrorKind.unavailable, detail=f"http_{status}")
    return ProviderError(ProviderErrorKind.unknown, detail=f"http_{status}")


def _map_exception(exc: BaseException) -> ProviderError:
    if isinstance(exc, APITimeoutError):
        return ProviderError(ProviderErrorKind.timeout, detail="sdk_timeout")
    if isinstance(exc, AuthenticationError):
        return ProviderError(ProviderErrorKind.auth, detail="http_401")
    if isinstance(exc, RateLimitError):
        return ProviderError(ProviderErrorKind.rate_limit, detail="http_429")
    if isinstance(exc, BadRequestError):
        status = getattr(exc, "status_code", 400)
        return ProviderError(
            ProviderErrorKind.bad_request,
            detail=_clip_detail(f"http_{status}" if isinstance(status, int) else "http_400"),
        )
    if isinstance(exc, InternalServerError):
        return ProviderError(ProviderErrorKind.unavailable, detail="http_500")
    if isinstance(exc, APIConnectionError):
        return ProviderError(ProviderErrorKind.unavailable, detail="sdk_connection")
    if isinstance(exc, APIStatusError):
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return _map_status(status)
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return _map_status(status)
    name = type(exc).__name__
    if name in {"APITimeoutError", "TimeoutError"}:
        return ProviderError(ProviderErrorKind.timeout, detail="sdk_timeout")
    if name in {"APIConnectionError", "ConnectionError"}:
        return ProviderError(ProviderErrorKind.unavailable, detail="sdk_connection")
    return ProviderError(ProviderErrorKind.unknown, detail="sdk_unknown")


def _usage_from(response: Any) -> Usage:
    usage = getattr(response, "usage", None)
    if usage is None:
        return Usage()
    input_tokens = getattr(usage, "prompt_tokens", None)
    if input_tokens is None:
        input_tokens = getattr(usage, "input_tokens", 0)
    output_tokens = getattr(usage, "completion_tokens", None)
    if output_tokens is None:
        output_tokens = getattr(usage, "output_tokens", 0)
    try:
        return Usage(input_tokens=int(input_tokens or 0), output_tokens=int(output_tokens or 0))
    except (TypeError, ValueError):
        return Usage()


def _success_from(response: Any) -> ProviderOutcome:
    response_id = getattr(response, "id", None)
    provider_request_id = response_id if isinstance(response_id, str) else None
    choices = getattr(response, "choices", None) or ()
    if not choices:
        return ProviderSuccess(
            payload=None,
            text=None,
            usage=_usage_from(response),
            provider_request_id=provider_request_id,
            finish_reason=None,
            refused=False,
        )
    choice = choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason == "content_filter":
        return ProviderError(ProviderErrorKind.content_policy, detail="content_filter")
    message = getattr(choice, "message", None)
    refusal = getattr(message, "refusal", None) if message is not None else None
    if isinstance(refusal, str) and refusal.strip():
        return ProviderError(ProviderErrorKind.refusal, detail="refusal")
    text = getattr(message, "content", None) if message is not None else None
    parsed = getattr(message, "parsed", None) if message is not None else None
    payload: Mapping[str, Any] | None
    if isinstance(parsed, Mapping):
        payload = parsed
    else:
        payload = None
    return ProviderSuccess(
        payload=payload,
        text=text if isinstance(text, str) else None,
        usage=_usage_from(response),
        provider_request_id=provider_request_id,
        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        refused=False,
    )


class OpenAICompatibleProvider:
    def __init__(self, client: OpenAIClient, model_aliases: Mapping[str, str]) -> None:
        self._client = client
        self._model_aliases = dict(model_aliases)

    def generate(self, request: ProviderRequest) -> ProviderOutcome:
        if request.temperature != 0:
            raise ValueError("V1 adapter requires temperature=0")
        model = self._model_aliases.get(request.model_alias)
        if model is None:
            return ProviderError(ProviderErrorKind.bad_request, detail="unknown_model_alias")
        remaining = (request.deadline - datetime.now(UTC)).total_seconds()
        if remaining <= 0:
            return ProviderError(ProviderErrorKind.timeout, detail="deadline_exceeded")
        schema_data = to_json_data(request.json_schema)
        if not isinstance(schema_data, dict):
            return ProviderError(ProviderErrorKind.bad_request, detail="invalid_json_schema")
        schema = cast(dict[str, Any], schema_data)
        raw_name = schema.pop(GATEWAY_SCHEMA_NAME_KEY, None)
        name = raw_name if isinstance(raw_name, str) and raw_name.strip() else _schema_name(schema)
        schema.pop("title", None)
        messages = cast(list[Any], to_json_data(request.messages))
        json.dumps(schema, allow_nan=False)
        json.dumps(messages, allow_nan=False)
        kwargs: dict[str, Any] = {
            "model": model,
            "temperature": 0,
            "max_tokens": request.max_output_tokens,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": name,
                    "strict": True,
                    "schema": schema,
                },
            },
            "timeout": remaining,
        }
        try:
            response = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            return _map_exception(exc)
        return _success_from(response)


def build_openai_client(*, api_key: str, base_url: str) -> OpenAIClient:
    from openai import OpenAI

    return cast(OpenAIClient, OpenAI(api_key=api_key, base_url=base_url))
