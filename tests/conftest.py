import os
import re
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("GATEWAY_API_KEYS", "test-suite-key")


def _markexpr_selects(expr: str, marker: str) -> bool:
    if re.search(rf"\bnot\s+{re.escape(marker)}\b", expr):
        return False
    return bool(re.search(rf"\b{re.escape(marker)}\b", expr))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    expr = config.option.markexpr or ""
    run_provider = os.environ.get("RUN_PROVIDER_SMOKE") == "1"
    run_slow = os.environ.get("RUN_SLOW") == "1" or _markexpr_selects(expr, "slow")
    skip_provider = pytest.mark.skip(
        reason="live LLM smoke requires RUN_PROVIDER_SMOKE=1 and pytest -m provider"
    )
    skip_slow = pytest.mark.skip(reason="slow load tests require RUN_SLOW=1 or pytest -m slow")
    for item in items:
        if item.get_closest_marker("provider") and not run_provider:
            item.add_marker(skip_provider)
        if item.get_closest_marker("slow") and not run_slow:
            item.add_marker(skip_slow)


if TYPE_CHECKING:
    from structured_output_gateway.config import Settings


@pytest.fixture
def settings() -> "Settings":
    from structured_output_gateway.config import Settings

    return Settings(environment="test", api_keys=("k",), _env_file=None)


@pytest.fixture
def client(settings: "Settings") -> TestClient:
    from structured_output_gateway.main import create_app

    return TestClient(create_app(settings))
