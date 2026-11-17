"""Security exporter: VulnerabilityReports + Kyverno denials -> ELK events (Handout P9.5)."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .events import Emitter, iso, make_event, utcnow
from .vulns import Finding, current_findings, load_embargo

log = logging.getLogger(__name__)

# "Pod prod/attack-unsigned: [verify-signature-and-scan] fail (blocked); <detail>"
DENIAL_RE = re.compile(
    r"^(?P<kind>\w+) (?P<ns>[^/]+)/(?P<name>\S+): "
    r"\[(?P<rule>[^\]]+)\] fail \(blocked\); (?P<detail>.*)$",
    re.S,
)
IMAGE_RE = re.compile(r"(docker\.io/[\w./-]+(?:@sha256:[0-9a-f]{64}|:[\w.-]+)|[\w.-]+:[\w.-]+)")


def parse_denial(message: str) -> dict[str, str] | None:
    m = DENIAL_RE.match(message.strip())
    if not m:
        return None
    out = m.groupdict()
    img = IMAGE_RE.search(out["detail"])
    out["image"] = img.group(1) if img else ""
    return out


class State:
    """Persisted exporter state so a restart neither re-emits nor forgets first-seen times."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.active: dict[str, dict[str, dict[str, Any]]] = {}  # workload -> cve -> info
        self.seen_events: list[str] = []
        if path.exists():
            data = json.loads(path.read_text())
            self.active = data.get("active", {})
            self.seen_events = data.get("seen_events", [])

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"active": self.active, "seen_events": self.seen_events[-500:]}))
        tmp.replace(self.path)


def diff_findings(
    state: State,
    current: dict[str, dict[str, Finding]],
    covered: set[str],
    now: datetime,
) -> list[dict[str, Any]]:
    """Compute cve_detected / cve_resolved events and update state in place."""
    events: list[dict[str, Any]] = []
    for workload in covered:
        prev = state.active.setdefault(workload, {})
        cur = current.get(workload, {})
        for cve_id, f in sorted(cur.items()):
            if cve_id in prev:
                continue
            prev[cve_id] = {"first_seen": iso(now), "finding": f.to_dict()}
            events.append(
                make_event(
                    "security",
                    "cve_detected",
                    "unknown",
                    "trivy-operator",
                    f"{f.severity} {cve_id} in {f.package} {f.installed} "
                    f"(fix {f.fixed}) on {workload}",
                    ts=now,
                    cve=f.as_cve(),
                    image={"repo": f.image_repo, "digest": f.image_digest},
                    workload=workload,
                    replicaset=f.replicaset,
                )
            )
        for cve_id in sorted(set(prev) - set(cur)):
            info = prev.pop(cve_id)
            first = datetime.fromisoformat(info["first_seen"].replace("Z", "+00:00"))
            f = info["finding"]
            new_digest = next(iter(cur.values())).image_digest if cur else ""
            events.append(
                make_event(
                    "security",
                    "cve_resolved",
                    "success",
                    "trivy-operator",
                    f"{cve_id} no longer present on {workload}",
                    ts=now,
                    cve={k: f[k] for k in ("severity", "package", "installed", "fixed")}
                    | {"id": cve_id},
                    image={"repo": f["image_repo"], "digest": new_digest},
                    workload=workload,
                    remediation={"mttr_seconds": round((now - first).total_seconds(), 1)},
                )
            )
    return events


def denial_events(state: State, raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    seen = set(state.seen_events)
    for ev in sorted(raw_events, key=lambda e: str(e.get("time"))):
        if ev["uid"] in seen:
            continue
        state.seen_events.append(ev["uid"])
        parsed = parse_denial(ev["message"])
        if not parsed:
            continue
        ts = ev["time"] if isinstance(ev["time"], datetime) else utcnow()
        out.append(
            make_event(
                "security",
                "admission_denied",
                "failure",
                "kyverno",
                f"{ev['policy']}/{parsed['rule']} blocked "
                f"{parsed['kind']} {parsed['ns']}/{parsed['name']}",
                ts=ts.astimezone(UTC),
                kyverno={
                    "policy": ev["policy"],
                    "rule": parsed["rule"],
                    "reason": parsed["detail"][:500],
                },
                kubernetes={
                    "namespace": parsed["ns"],
                    "resource": f"{parsed['kind']}/{parsed['name']}",
                },
                image={"ref": parsed["image"]} if parsed["image"] else None,
                source="kyverno-event",
            )
        )
    return out


def run(
    kube,
    emitter: Emitter,
    state: State,
    *,
    namespace: str,
    deployment: str,
    embargo_file: str | None,
    interval: float,
    once: bool = False,
) -> None:
    while True:
        try:
            reports = kube.vulnerability_reports(namespace)
            active = kube.active_replicasets(namespace, deployment)
            current, covered = current_findings(
                reports, active, load_embargo(embargo_file), namespace
            )
            events = diff_findings(state, current, covered, utcnow())
            events += denial_events(state, kube.kyverno_violation_events())
            for ev in events:
                emitter.emit(ev)
                log.info("%s: %s", ev["event"]["type"], ev["message"])
            state.save()
        except Exception:  # never crash the loop on API errors
            log.exception("exporter iteration failed; retrying")
        if once:
            return
        time.sleep(interval)
