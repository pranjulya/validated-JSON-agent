from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Protocol, runtime_checkable

type CancellationToken = Callable[[], bool]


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


@runtime_checkable
class Sleeper(Protocol):
    def sleep(self, seconds: float) -> None:
        """Suspend execution for the supplied duration."""
        ...


@runtime_checkable
class RandomSource(Protocol):
    def uniform(self, minimum: float, maximum: float) -> float:
        """Return a value sampled uniformly from the inclusive range."""
        ...
