"""In-memory rolling-window rate limiting for upload API keys."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """Allow a fixed number of requests per key in a rolling time window.

    ``check`` records an allowed request and returns ``(allowed, retry_after)``.
    Rejected requests are not recorded. The clock is injectable for deterministic
    tests and defaults to the monotonic clock.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock if clock is not None else time.monotonic
        self._requests: dict[str, deque[float]] = {}

    def check(self, key: str) -> tuple[bool, int]:
        """Return whether ``key`` may make a request and the retry delay."""
        now = self._clock()
        requests = self._requests.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while requests and requests[0] <= cutoff:
            requests.popleft()
        if len(requests) >= self.limit:
            retry_after = max(1, math.ceil(requests[0] + self.window_seconds - now))
            return False, retry_after
        requests.append(now)
        return True, 0

    def allow(self, key: str) -> bool:
        """Return only the allowed flag for callers that do not need a delay."""
        return self.check(key)[0]
