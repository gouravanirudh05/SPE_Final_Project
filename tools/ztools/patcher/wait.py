"""Polling helpers with finite timeouts (Handout P11.2/P11.4)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


def poll[T](
    fn: Callable[[], T | None],
    timeout: float,
    interval: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> T | None:
    """Call fn until it returns a non-None value or the timeout expires."""
    deadline = clock() + timeout
    while True:
        try:
            value = fn()
        except Exception as exc:  # transient API/network error: keep polling until timeout
            log.warning("poll error (will retry): %s", exc)
            value = None
        if value is not None:
            return value
        if clock() >= deadline:
            return None
        sleep(interval)


def for_status(gh, sha: str, context: str, timeout: float, interval: float = 15, **kw) -> str:
    """Wait for a terminal commit status on the EXACT sha: success|failure|error|timeout."""

    def check():
        state = gh.status_for(sha, context)
        return state if state in {"success", "failure", "error"} else None

    return poll(check, timeout, interval, **kw) or "timeout"
