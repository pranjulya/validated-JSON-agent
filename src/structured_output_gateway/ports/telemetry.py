from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, runtime_checkable


@runtime_checkable
class Telemetry(Protocol):
    def emit(self, event_name: str, fields: Mapping[str, object]) -> None:
        """Emit content-free metadata; adapters must swallow exporter failures."""
        ...
