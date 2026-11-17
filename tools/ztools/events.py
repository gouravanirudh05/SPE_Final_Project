"""ECS-like events (Handout §B6) and a resilient Logstash HTTP emitter."""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from typing import Any

import requests

log = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_event(
    dataset: str,
    type_: str,
    outcome: str,
    service: str,
    message: str,
    ts: datetime | None = None,
    **fields: Any,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "@timestamp": iso(ts or utcnow()),
        "event": {"dataset": dataset, "type": type_, "outcome": outcome},
        "service": {"name": service},
        "message": message,
    }
    for key, value in fields.items():
        if value is not None:
            event[key] = value
    return event


class Emitter:
    """POSTs events to Logstash. Retries with backoff; never raises."""

    def __init__(self, url: str | None = None, retries: int = 4, dry_run: bool = False) -> None:
        self.url = url or os.environ.get("LOGSTASH_URL", "http://logstash:8085")
        self.retries = retries
        self.dry_run = dry_run
        self.sent: list[dict[str, Any]] = []

    def emit(self, event: dict[str, Any]) -> bool:
        self.sent.append(event)
        if self.dry_run:
            log.info("event (dry-run): %s %s", event["event"]["type"], event.get("message"))
            return True
        delay = 1.0
        for attempt in range(1, self.retries + 1):
            try:
                resp = requests.post(self.url, json=event, timeout=5)
                if resp.status_code < 300:
                    return True
                log.warning("logstash HTTP %s (attempt %d)", resp.status_code, attempt)
            except requests.RequestException as exc:
                log.warning("logstash unreachable (attempt %d): %s", attempt, exc)
            time.sleep(delay)
            delay *= 2
        log.error("dropping event %s after %d attempts", event["event"]["type"], self.retries)
        return False
