import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ztools.exporter import (
    State,
    covered_digests,
    denial_events,
    diff_findings,
    parse_denial,
    posture_events,
)
from ztools.vulns import current_findings, findings_from_report, load_embargo

FIX = Path(__file__).parent / "fixtures"
T0 = datetime(2026, 11, 17, 10, 0, tzinfo=UTC)


@pytest.fixture
def report():
    return json.loads((FIX / "vulnreport-old-high.json").read_text())


@pytest.fixture
def state(tmp_path):
    return State(tmp_path / "state.json")


def clean(report, rs="zt-app-newrs", digest="sha256:" + "b" * 64):
    r = copy.deepcopy(report)
    r["report"]["vulnerabilities"] = []
    r["metadata"]["labels"]["trivy-operator.resource.name"] = rs
    r["report"]["artifact"]["digest"] = digest
    return r


def test_findings_only_high_critical_with_fix(report):
    r = copy.deepcopy(report)
    r["report"]["vulnerabilities"] += [
        {
            "vulnerabilityID": "CVE-LOW",
            "resource": "x",
            "installedVersion": "1",
            "fixedVersion": "2",
            "severity": "LOW",
        },
        {
            "vulnerabilityID": "CVE-NOFIX",
            "resource": "y",
            "installedVersion": "1",
            "fixedVersion": "",
            "severity": "HIGH",
        },
    ]
    ids = {f.cve_id for f in findings_from_report(r)}
    assert "CVE-LOW" not in ids and "CVE-NOFIX" not in ids
    assert ids == {"CVE-2026-109518", "CVE-2026-84782"}
    f = findings_from_report(r)[0]
    assert f.workload == "prod/zt-app"
    assert f.image_repo == "index.docker.io/gouravanirudh05/zt-app"


def test_only_active_replicasets_count(report):
    current, covered = current_findings([report], active_replicasets={"other-rs"})
    assert current == {} and covered == set()
    current, covered = current_findings([report], active_replicasets={"zt-app-5fbf9f9bdd"})
    assert set(current["prod/zt-app"]) == {"CVE-2026-109518", "CVE-2026-84782"}


def test_embargo_hides_cves(report, tmp_path):
    emb = tmp_path / "embargo.txt"
    emb.write_text("# simulated embargo\nCVE-2026-109518\n\n")
    current, _ = current_findings([report], {"zt-app-5fbf9f9bdd"}, load_embargo(emb))
    assert set(current["prod/zt-app"]) == {"CVE-2026-84782"}
    assert load_embargo(tmp_path / "missing.txt") == set()


def test_detect_once_then_resolve_with_mttr(report, state):
    active = {"zt-app-5fbf9f9bdd"}
    cur, cov = current_findings([report], active)
    evs = diff_findings(state, cur, cov, T0)
    assert [e["event"]["type"] for e in evs] == ["cve_detected", "cve_detected"]
    assert evs[0]["event"]["dataset"] == "security"
    assert evs[0]["cve"]["severity"] == "HIGH" and evs[0]["cve"]["fixed"]
    # same report again: de-duplicated
    assert diff_findings(state, cur, cov, T0 + timedelta(seconds=30)) == []
    # rollout in progress: new RS active but not scanned yet -> no change
    cur, cov = current_findings([report], {"zt-app-newrs"})
    assert diff_findings(state, cur, cov, T0 + timedelta(seconds=60)) == []
    # new RS scanned clean -> both resolved with MTTR
    cur, cov = current_findings([clean(report)], {"zt-app-newrs"})
    evs = diff_findings(state, cur, cov, T0 + timedelta(minutes=7))
    assert {e["event"]["type"] for e in evs} == {"cve_resolved"}
    assert all(e["remediation"]["mttr_seconds"] == 420.0 for e in evs)
    assert evs[0]["image"]["digest"] == ""  # clean report has no findings to carry a digest


def test_report_deletion_does_not_resolve(report, state):
    cur, cov = current_findings([report], {"zt-app-5fbf9f9bdd"})
    diff_findings(state, cur, cov, T0)
    cur, cov = current_findings([], {"zt-app-5fbf9f9bdd"})  # simulate-cve deleted reports
    assert diff_findings(state, cur, cov, T0 + timedelta(seconds=10)) == []
    assert len(state.active["prod/zt-app"]) == 2


def test_state_persists(report, tmp_path):
    s1 = State(tmp_path / "s.json")
    cur, cov = current_findings([report], {"zt-app-5fbf9f9bdd"})
    diff_findings(s1, cur, cov, T0)
    s1.save()
    s2 = State(tmp_path / "s.json")
    assert diff_findings(s2, cur, cov, T0) == []


KYVERNO_MSG = (
    "Pod prod/attack-unsigned: [verify-signature-and-scan] fail (blocked); failed to verify "
    "image docker.io/gouravanirudh05/zt-app@sha256:" + "a" * 64 + ": .attestors[0].entries[0].keys:"
    " no signatures found"
)


def test_parse_denial():
    d = parse_denial(KYVERNO_MSG)
    assert d["rule"] == "verify-signature-and-scan"
    assert d["ns"] == "prod" and d["name"] == "attack-unsigned"
    assert d["image"].startswith("docker.io/gouravanirudh05/zt-app@sha256:")
    assert parse_denial("Pod prod/x: [r] pass") is None


def test_denial_events_dedup(state):
    raw = [
        {
            "uid": "u1",
            "policy": "verify-signature-and-scan",
            "message": KYVERNO_MSG,
            "time": T0,
            "source": "kyverno-admission",
        }
    ]
    evs = denial_events(state, raw)
    assert len(evs) == 1
    e = evs[0]
    assert e["event"]["type"] == "admission_denied" and e["event"]["dataset"] == "security"
    assert e["kyverno"]["rule"] == "verify-signature-and-scan"
    assert "no signatures found" in e["kyverno"]["reason"]
    assert denial_events(state, raw) == []


def test_unknown_severity_falls_back_to_cvss(report):
    r = copy.deepcopy(report)
    for v, score in zip(r["report"]["vulnerabilities"], [8.1, 8.1, 9.8, 5.0], strict=False):
        v["severity"], v["score"] = "UNKNOWN", score
    sev = {(f.cve_id, f.package): f.severity for f in findings_from_report(r)}
    assert sev[("CVE-2026-109518", "apt")] == "HIGH"
    assert "CRITICAL" in sev.values()
    assert len(sev) == 3  # the 5.0 entry stays UNKNOWN and is not actionable


def test_posture_gauge_rises_and_drops(report):
    for rep, rs, high in ((report, "zt-app-5fbf9f9bdd", 2), (clean(report), "zt-app-newrs", 0)):
        cur, _ = current_findings([rep], {rs})
        (e,) = posture_events(cur, covered_digests([rep], {rs}), T0)
        assert e["scan"] == {"critical": 0, "high": high}
        assert e["image"]["digest"] == rep["report"]["artifact"]["digest"]
    assert covered_digests([report], {"other"}) == {}
