from __future__ import annotations

import hashlib
import threading
import time as _time


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = max(1, per_minute)
        self._window: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        ts = now if now is not None else _time.monotonic()
        with self._lock:
            bucket = self._window.setdefault(key, [])
            cutoff = ts - 60.0
            bucket[:] = [t for t in bucket if t > cutoff]
            if len(bucket) >= self.per_minute:
                return False
            bucket.append(ts)
            return True


class ConcurrencyLimiter:
    def __init__(self, max_concurrency: int) -> None:
        self.max_concurrency = max(1, max_concurrency)
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str) -> bool:
        with self._lock:
            count = self._counts.get(key, 0)
            if count >= self.max_concurrency:
                return False
            self._counts[key] = count + 1
            return True

    def release(self, key: str) -> None:
        with self._lock:
            count = self._counts.get(key, 0)
            if count <= 1:
                self._counts.pop(key, None)
            else:
                self._counts[key] = count - 1


def limiter_key(token: str | None) -> str:
    raw = token or "unauthenticated"
    return hashlib.sha256(raw.encode()).hexdigest()
