"""Lightweight in-memory sliding-window rate limiter (no Redis required)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import AppError


class SlidingWindowRateLimiter:
    """Thread-safe in-process sliding-window rate limiter keyed by (bucket, client_key)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, *, bucket: str, client_key: str, max_attempts: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)
        with self._lock:
            queue = self._events[key]
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if len(queue) >= max_attempts:
                retry_after = max(1, int(queue[0] + window_seconds - now) + 1)
                raise AppError(
                    status_code=429,
                    code="RATE_LIMITED",
                    message="Too many authentication attempts. Please try again shortly.",
                    headers={"Retry-After": str(retry_after)},
                )
            queue.append(now)

    def reset(self) -> None:
        """Clear recorded windows (intended for isolated unit/integration tests)."""
        with self._lock:
            self._events.clear()


auth_rate_limiter = SlidingWindowRateLimiter()


def enforce_auth_rate_limit(request: Request, bucket: str) -> None:
    """FastAPI helper enforcing configurable per-IP sliding-window limits on auth routes."""
    settings = get_settings()
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    auth_rate_limiter.check(
        bucket=bucket,
        client_key=client_ip,
        max_attempts=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )


def enforce_eval_rate_limit(request: Request) -> None:
    """Enforce configurable per-IP sliding-window limits on POST /api/eval/token.

    Limitation: in-memory per-process limiter resets on restart and is not shared
    across multiple worker processes/instances (acceptable for single-instance
    free-tier deployment without Redis).
    """
    settings = get_settings()
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    auth_rate_limiter.check(
        bucket="eval:token",
        client_key=client_ip,
        max_attempts=settings.eval_rate_limit_max_attempts,
        window_seconds=settings.eval_rate_limit_window_seconds,
    )
