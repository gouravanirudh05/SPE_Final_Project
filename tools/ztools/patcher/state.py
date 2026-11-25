"""Persistent patcher state: first-seen times (MTTR), failures (cooldown), PRs."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


class PatcherState:
    def __init__(self, path: Path) -> None:
        self.path = path
        data: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
        self.first_seen: dict[str, str] = data.get("first_seen", {})
        self.failures: dict[str, str] = data.get("failures", {})
        self.prs: dict[str, int] = data.get("prs", {})
        self.pending: dict[str, dict[str, Any]] = data.get("pending", {})
        self.done: dict[str, str] = data.get("done", {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "first_seen": self.first_seen,
                    "failures": self.failures,
                    "prs": self.prs,
                    "pending": self.pending,
                    "done": self.done,
                },
                indent=1,
            )
        )
        tmp.replace(self.path)

    def mark_seen(self, rid: str, now: datetime) -> datetime:
        self.first_seen.setdefault(rid, now.isoformat())
        return datetime.fromisoformat(self.first_seen[rid])

    def in_cooldown(self, rid: str, now: datetime, cooldown: timedelta) -> bool:
        ts = self.failures.get(rid)
        return bool(ts) and now - datetime.fromisoformat(ts) < cooldown

    def mark_failed(self, rid: str, now: datetime) -> None:
        self.failures[rid] = now.isoformat()
