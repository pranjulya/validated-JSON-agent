"""OpenAI-compatible native structured output provider adapter."""

import time
from typing import Any

import httpx

from structured_output_gateway.domain.failures import FailureCode
from structured_output_gateway.domain.types import UsageMetrics
from structured_output_gateway.ports.provider import (
    LLMProviderPort,
    ProviderRequest,
    ProviderResponse,
)


class OpenAIStructuredOutputAdapter(LLMProviderPort):
    """Production provider adapter communicating with OpenAI-compatible Chat Completions API."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        default_model: str = "gpt-4o-mini",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._default_model = default_model
        self._client = http_client

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        start_time = time.monotonic()
        client = self._client or httpx.AsyncClient(timeout=request.timeout_seconds)

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if request.correlation_id:
            headers["X-Correlation-ID"] = request.correlation_id

        payload: dict[str, Any] = {
            "model": request.model_alias
            if request.model_alias != "default"
            else self._default_model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": request.provider_safe_schema,
            },
        }

        try:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            elapsed_ms = (time.monotonic() - start_time) * 1000.0

            if resp.status_code == 401 or resp.status_code == 403:
                return ProviderResponse(
                    success=False,
                    failure_code=FailureCode.PROVIDER_AUTH_ERROR,
                    error_message="Provider authentication failed.",
                )

            if resp.status_code == 429:
                return ProviderResponse(
                    success=False,
                    failure_code=FailureCode.PROVIDER_RATE_LIMIT,
                    error_message="Provider rate limit exceeded.",
                )

            if resp.status_code in (500, 502, 503, 504):
                return ProviderResponse(
                    success=False,
                    failure_code=FailureCode.PROVIDER_UNAVAILABLE,
                    error_message="Provider service unavailable.",
                )

            if resp.status_code != 200:
                return ProviderResponse(
                    success=False,
                    failure_code=FailureCode.PROVIDER_BAD_REQUEST,
                    error_message=f"Provider returned unexpected status {resp.status_code}.",
                )

            data = resp.json()
            choice = data["choices"][0]
            message = choice["message"]

            if message.get("refusal"):
                return ProviderResponse(
                    success=False,
                    is_refusal=True,
                    failure_code=FailureCode.PROVIDER_REFUSAL,
                    error_message="Model refused the request.",
                )

            raw_content = message.get("content", "")
            usage_data = data.get("usage", {})

            return ProviderResponse(
                success=True,
                raw_text=raw_content,
                finish_reason=choice.get("finish_reason"),
                provider_request_id=data.get("id"),
                usage=UsageMetrics(
                    input_tokens=usage_data.get("prompt_tokens"),
                    output_tokens=usage_data.get("completion_tokens"),
                    latency_ms=elapsed_ms,
                ),
            )

        except httpx.TimeoutException:
            return ProviderResponse(
                success=False,
                failure_code=FailureCode.PROVIDER_TIMEOUT,
                error_message="Provider request timed out.",
            )
        except Exception as err:
            return ProviderResponse(
                success=False,
                failure_code=FailureCode.PROVIDER_UNAVAILABLE,
                error_message=f"Provider connection error: {type(err).__name__}",
            )
        finally:
            if self._client is None:
                await client.aclose()
