from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from structured_output_gateway.application.structured_generation import StructuredGenerationService
from structured_output_gateway.config import Settings
from structured_output_gateway.domain.registry import build_default_registry
from structured_output_gateway.main import create_app
from structured_output_gateway.ports.provider import (
    LLMProvider,
    ProviderError,
    ProviderSuccess,
    Usage,
)

GOLDEN_ROOT = Path("tests/golden/sources")
SCHEMAS = ("customer_profile", "invoice_extraction", "support_ticket")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=UTC)


class SequenceIds:
    def __init__(self) -> None:
        self._n = 0

    def request_id(self) -> str:
        self._n += 1
        return f"req_{self._n:032d}"


class RepeatProvider:
    def __init__(self, outcome: ProviderSuccess | ProviderError) -> None:
        self.outcome = outcome
        self.calls = 0

    def generate(self, request):  # type: ignore[no-untyped-def]
        self.calls += 1
        return self.outcome


def load_golden_cases() -> list[tuple[Path, dict[str, Any]]]:
    cases: list[tuple[Path, dict[str, Any]]] = []
    for schema in SCHEMAS:
        directory = GOLDEN_ROOT / schema
        for path in sorted(directory.glob("*.json")):
            cases.append((path, json.loads(path.read_text(encoding="utf-8"))))
    return cases


def success_from_case(case: dict[str, Any]) -> ProviderSuccess:
    payload = case.get("fake_payload")
    text = case.get("fake_text")
    if text is None and payload is not None:
        text = json.dumps(payload)
    return ProviderSuccess(
        payload=payload,
        text=text,
        usage=Usage(input_tokens=8, output_tokens=8),
        provider_request_id=None,
        finish_reason="stop",
        refused=False,
    )


def eval_client(
    provider: LLMProvider,
    *,
    rate_limit_per_minute: int = 60,
    max_concurrency: int = 8,
    sleeper: object | None = None,
    random_source: object | None = None,
    clock: object | None = None,
) -> TestClient:
    settings = Settings(
        environment="test",
        api_keys=("k",),
        _env_file=None,
        rate_limit_per_minute=rate_limit_per_minute,
        max_concurrency=max_concurrency,
    )
    service = StructuredGenerationService(
        registry=build_default_registry(),
        provider=provider,
        clock=clock or SystemClock(),
        id_factory=SequenceIds(),
        max_validation_repairs=2,
        sleeper=sleeper,  # type: ignore[arg-type]
        random_source=random_source,  # type: ignore[arg-type]
    )
    return TestClient(create_app(settings, generation_service=service))


def auth() -> dict[str, str]:
    return {"Authorization": "Bearer k"}
