from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime:
        """Return a timezone-aware UTC instant."""
        ...


@runtime_checkable
class IdFactory(Protocol):
    def request_id(self) -> str:
        """Return a request identifier beginning with ``req_``."""
        ...
