"""Clock port interface for deterministic time testing."""

import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime


class ClockPort(ABC):
    """Abstract clock port."""

    @abstractmethod
    def now_utc(self) -> datetime:
        raise NotImplementedError

    @abstractmethod
    def monotonic(self) -> float:
        raise NotImplementedError


class SystemClock(ClockPort):
    """Standard system clock implementation."""

    def now_utc(self) -> datetime:
        return datetime.now(UTC)

    def monotonic(self) -> float:
        return time.monotonic()
