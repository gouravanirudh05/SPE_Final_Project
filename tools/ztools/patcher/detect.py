"""Detection: actionable runtime findings for prod, grouped into one remediation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from ..vulns import L_KIND, L_NAME, L_NS, Finding, findings_from_report


@dataclass(frozen=True)
class FindingSet:
    findings: tuple[Finding, ...]

    @property
    def cve_ids(self) -> list[str]:
        return sorted({f.cve_id for f in self.findings})

    @property
    def image_digest(self) -> str:
        return self.findings[0].image_digest if self.findings else ""

    def by_cve(self) -> dict[str, list[Finding]]:
        out: dict[str, list[Finding]] = {}
        for f in self.findings:
            out.setdefault(f.cve_id, []).append(f)
        return out


def remediation_id(cve_ids: list[str], base_image: str) -> str:
    """autofix-<sha1(sorted CVE IDs + current base image)[:10]> (Handout P10.2)."""
    payload = ("\n".join(sorted(cve_ids)) + "\n" + base_image).encode()
    return "autofix-" + hashlib.sha1(payload, usedforsecurity=False).hexdigest()[:10]


def detect(
    reports: list[dict[str, Any]],
    active_replicasets: set[str],
    embargo: set[str],
    namespace: str = "prod",
) -> FindingSet:
    """HIGH+ findings with a fixed version, from reports of currently running ReplicaSets in
    `namespace` only (the patcher never acts on other namespaces)."""
    rows: set[Finding] = set()
    for report in reports:
        labels = report.get("metadata", {}).get("labels", {})
        if labels.get(L_NS) != namespace or labels.get(L_KIND) != "ReplicaSet":
            continue
        if labels.get(L_NAME) not in active_replicasets:
            continue
        rows.update(f for f in findings_from_report(report) if f.cve_id not in embargo)
    return FindingSet(tuple(sorted(rows, key=lambda f: (f.cve_id, f.package))))
