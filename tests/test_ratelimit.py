"""Tests for the per-key rolling-window rate limiter."""

from __future__ import annotations

from switchbot_frame_bridge.ratelimit import RateLimiter


def test_limit_is_per_key_and_reports_retry_after():
    now = [100.0]
    limiter = RateLimiter(2, window_seconds=60, clock=lambda: now[0])

    assert limiter.check("alice") == (True, 0)
    assert limiter.check("alice") == (True, 0)
    assert limiter.check("alice") == (False, 60)
    assert limiter.check("bob") == (True, 0)


def test_old_requests_leave_the_rolling_window():
    now = [0.0]
    limiter = RateLimiter(1, window_seconds=60, clock=lambda: now[0])

    assert limiter.check("alice") == (True, 0)
    now[0] = 30.0
    assert limiter.check("alice") == (False, 30)
    now[0] = 60.0
    assert limiter.check("alice") == (True, 0)


def test_retry_after_is_at_least_one_second():
    now = [10.0]
    limiter = RateLimiter(1, window_seconds=60, clock=lambda: now[0])

    assert limiter.check("alice") == (True, 0)
    now[0] = 69.1
    allowed, retry_after = limiter.check("alice")

    assert not allowed
    assert retry_after == 1
