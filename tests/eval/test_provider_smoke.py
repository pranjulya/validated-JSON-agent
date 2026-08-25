from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from structured_output_gateway.infrastructure.providers.openai_compatible import (
    OpenAICompatibleProvider,
    build_openai_client,
)
from structured_output_gateway.ports.provider import LLMProvider, ProviderRequest
from tests.eval.helpers import (
    SCHEMAS,
    RepeatProvider,
    auth,
    eval_client,
    load_golden_cases,
    success_from_case,
)

LIVE_CAP = 3
_LIVE_CALLS = 0


class LiveCapExceeded(AssertionError):
    pass


class CappedProvider:
    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner

    def generate(self, request: ProviderRequest):  # type: ignore[no-untyped-def]
        global _LIVE_CALLS
        _LIVE_CALLS += 1
        if _LIVE_CALLS > LIVE_CAP:
            raise LiveCapExceeded(f"live provider cap {LIVE_CAP} exceeded")
        return self._inner.generate(request)


def test_live_cap_rejects_fourth_call() -> None:
    global _LIVE_CALLS
    _LIVE_CALLS = 0
    inner = RepeatProvider(
        success_from_case(next(c for _, c in load_golden_cases() if c["expect_layer"] == "pass"))
    )
    capped = CappedProvider(inner)
    dummy = ProviderRequest(
        messages=({"role": "user", "content": "x"},),
        json_schema={"type": "object"},
        model_alias="default",
        max_output_tokens=16,
        deadline=datetime.now(tz=UTC),
        schema_name="customer_profile_v1",
    )
    for _ in range(LIVE_CAP):
        capped.generate(dummy)
    with pytest.raises(LiveCapExceeded):
        capped.generate(dummy)


def test_pyproject_declares_provider_and_slow_markers() -> None:
    text = Path("pyproject.toml").read_text(encoding="utf-8")
    assert "provider:" in text
    assert "slow:" in text
    assert LIVE_CAP == 3


@pytest.mark.provider
def test_live_smoke_one_happy_path_per_schema() -> None:
    if os.environ.get("RUN_PROVIDER_SMOKE") != "1":
        pytest.skip("RUN_PROVIDER_SMOKE not set")
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("GATEWAY_PROVIDER_API_KEY")
    if not api_key:
        pytest.skip("OPENAI_API_KEY not set")

    global _LIVE_CALLS
    _LIVE_CALLS = 0
    from structured_output_gateway.config import Settings

    settings = Settings(_env_file=None)
    inner = OpenAICompatibleProvider(
        build_openai_client(api_key=api_key, base_url=settings.provider_base_url),
        dict(settings.provider_model_aliases),
    )
    provider = CappedProvider(inner)
    client = eval_client(provider)
    live_cases = [case for _, case in load_golden_cases() if case.get("live")]
    assert len(live_cases) == LIVE_CAP
    seen: set[str] = set()
    for case in live_cases:
        seen.add(case["schema_name"])
        resp = client.post(
            "/v1/generations",
            headers=auth(),
            json={
                "schema_name": case["schema_name"],
                "schema_version": case["schema_version"],
                "input": case["input"],
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        if case["schema_name"] == "customer_profile":
            assert "@" in data["email"]
            assert isinstance(data["name"], str) and data["name"].strip()
        elif case["schema_name"] == "invoice_extraction":
            assert data["currency"].isupper()
            assert data["line_items"]
        else:
            assert len(data["title"]) >= 5
            if data["category"] == "security":
                assert data["priority"] in {"high", "urgent"}
    assert seen == set(SCHEMAS)
    assert _LIVE_CALLS <= LIVE_CAP
