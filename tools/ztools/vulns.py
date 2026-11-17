"""Turn Trivy Operator VulnerabilityReports into findings (pure functions, unit-tested)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ACTIONABLE = {"HIGH", "CRITICAL"}
L_NS = "trivy-operator.resource.namespace"
L_KIND = "trivy-operator.resource.kind"
L_NAME = "trivy-operator.resource.name"
L_CONTAINER = "trivy-operator.container.name"


@dataclass(frozen=True)
class Finding:
    cve_id: str
    severity: str
    package: str
    installed: str
    fixed: str
    image_repo: str
    image_digest: str
    workload: str  # "<namespace>/<container>"
    replicaset: str

    def as_cve(self) -> dict[str, str]:
        return {
            "id": self.cve_id,
            "severity": self.severity,
            "package": self.package,
            "installed": self.installed,
            "fixed": self.fixed,
        }

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def load_embargo(path: str | Path | None) -> set[str]:
    """CVE IDs hidden from the tools until simulate-cve.sh --fallback empties the file."""
    if not path:
        return set()
    p = Path(path)
    if not p.exists():
        return set()
    return {
        line.strip()
        for line in p.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }


def effective_severity(v: dict[str, Any]) -> str:
    """Severity with a CVSS fallback for trivy-operator bug #3022 (>= v0.32.0): the operator
    writes UNKNOWN when Trivy's SeveritySource is empty. Reports are already filtered by
    Trivy to HIGH,CRITICAL, so an UNKNOWN entry is re-derived from its CVSS v3 score."""
    severity = (v.get("severity") or "").upper()
    if severity != "UNKNOWN":
        return severity
    score = v.get("score")
    if isinstance(score, int | float):
        if score >= 9.0:
            return "CRITICAL"
        if score >= 7.0:
            return "HIGH"
    return severity


def findings_from_report(report: dict[str, Any]) -> list[Finding]:
    labels = report.get("metadata", {}).get("labels", {})
    body = report.get("report", {})
    artifact = body.get("artifact", {})
    registry = body.get("registry", {}).get("server", "")
    repo = artifact.get("repository", "")
    image_repo = f"{registry}/{repo}" if registry and repo else repo
    workload = f"{labels.get(L_NS, '')}/{labels.get(L_CONTAINER, '')}"
    out = []
    for v in body.get("vulnerabilities") or []:
        severity = effective_severity(v)
        fixed = v.get("fixedVersion") or ""
        if severity not in ACTIONABLE or not fixed:
            continue
        out.append(
            Finding(
                cve_id=v.get("vulnerabilityID", ""),
                severity=severity,
                package=v.get("resource", ""),
                installed=v.get("installedVersion", ""),
                fixed=fixed,
                image_repo=image_repo,
                image_digest=artifact.get("digest", ""),
                workload=workload,
                replicaset=labels.get(L_NAME, ""),
            )
        )
    return out


def current_findings(
    reports: list[dict[str, Any]],
    active_replicasets: set[str],
    embargo: set[str] | None = None,
    namespace: str = "prod",
) -> tuple[dict[str, dict[str, Finding]], set[str]]:
    """Return ({workload: {cve_id: Finding}}, workloads_with_a_current_report).

    Only reports for ReplicaSets that currently run pods count, so stale reports of old
    revisions can neither raise nor resolve a finding.
    """
    embargo = embargo or set()
    by_workload: dict[str, dict[str, Finding]] = {}
    covered: set[str] = set()
    for report in reports:
        labels = report.get("metadata", {}).get("labels", {})
        if labels.get(L_NS) != namespace or labels.get(L_KIND) != "ReplicaSet":
            continue
        if labels.get(L_NAME) not in active_replicasets:
            continue
        workload = f"{labels.get(L_NS)}/{labels.get(L_CONTAINER)}"
        covered.add(workload)
        bucket = by_workload.setdefault(workload, {})
        for finding in findings_from_report(report):
            if finding.cve_id not in embargo:
                bucket.setdefault(finding.cve_id, finding)
    return by_workload, covered
