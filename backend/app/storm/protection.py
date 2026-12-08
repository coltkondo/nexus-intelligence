"""Process-local guards for browser-triggered provider requests.

STORM already caches and coalesces requests, but cache misses from several
browser sessions could otherwise burst through to a provider. These guards add
bounded concurrency, a rolling per-minute request cap, a daily budget and a
short cooldown after a provider explicitly throttles or fails. They are
deliberately process-local: no Redis or additional service is required, and the
scheduler's shared PostgreSQL ledger remains the authoritative budget.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager


class ProviderGuardError(Exception):
    """A guarded provider request was refused before it reached the network."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ProviderGuard:
    def __init__(
        self,
        name: str,
        *,
        max_concurrent: int = 4,
        requests_per_minute: int = 120,
        daily_budget: int = 2000,
        cooldown_seconds: int = 60,
    ) -> None:
        self.name = name
        self.max_concurrent = max(1, max_concurrent)
        self.requests_per_minute = max(1, requests_per_minute)
        self.daily_budget = max(1, daily_budget)
        self.cooldown_seconds = max(1, cooldown_seconds)
        self._semaphore = threading.BoundedSemaphore(self.max_concurrent)
        self._lock = threading.Lock()
        self._recent: deque[float] = deque()
        self._day = time.monotonic()
        self._daily = 0
        self._cooldown_until = 0.0

    def _check(self, now: float) -> None:
        if now < self._cooldown_until:
            raise ProviderGuardError("cooldown")
        while self._recent and now - self._recent[0] >= 60:
            self._recent.popleft()
        if len(self._recent) >= self.requests_per_minute:
            raise ProviderGuardError("rate_limited")
        if now - self._day >= 86_400:
            self._day = now
            self._daily = 0
        if self._daily >= self.daily_budget:
            raise ProviderGuardError("budget_exhausted")

    @contextmanager
    def slot(self, *, timeout: float = 2.0) -> Iterator[None]:
        if not self._semaphore.acquire(timeout=max(0.1, timeout)):
            raise ProviderGuardError("busy")
        admitted = False
        try:
            with self._lock:
                now = time.monotonic()
                self._check(now)
                self._recent.append(now)
                self._daily += 1
                admitted = True
            yield
        finally:
            self._semaphore.release()
            if not admitted:
                # The guards rejected before any request was made.
                pass

    def penalty(self, error: object, *, default: int = 30) -> None:
        """Open a cooldown for an explicit throttle or upstream failure."""
        code = str(error)
        seconds = self.cooldown_seconds
        if "http_429" in code or "rate" in code:
            seconds = max(seconds, 120)
        elif "http_5" not in code and "timeout" not in code and "transport" not in code:
            seconds = min(seconds, default)
        with self._lock:
            self._cooldown_until = max(self._cooldown_until, time.monotonic() + seconds)

    def reset(self) -> None:
        with self._lock:
            self._recent.clear()
            self._daily = 0
            self._day = time.monotonic()
            self._cooldown_until = 0


GEOCODE_GUARD = ProviderGuard(
    "geocoding", max_concurrent=4, requests_per_minute=30, daily_budget=1500
)
POINT_GUARD = ProviderGuard(
    "open_meteo", max_concurrent=6, requests_per_minute=90, daily_budget=1500
)
TILE_GUARD = ProviderGuard(
    "radar_tiles", max_concurrent=8, requests_per_minute=240, daily_budget=2000
)
ATMOSPHERE_GUARD = ProviderGuard(
    "atmosphere", max_concurrent=4, requests_per_minute=120, daily_budget=1500
)
SATELLITE_GUARD = ProviderGuard(
    "satellite_tiles", max_concurrent=4, requests_per_minute=240, daily_budget=3000
)


def reset_all() -> None:
    for guard in (
        GEOCODE_GUARD,
        POINT_GUARD,
        TILE_GUARD,
        ATMOSPHERE_GUARD,
        SATELLITE_GUARD,
    ):
        guard.reset()
