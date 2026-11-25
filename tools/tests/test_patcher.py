import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ztools.events import Emitter
from ztools.patcher.core import Config, Patcher
from ztools.patcher.detect import detect, remediation_id
from ztools.patcher.fix import (
    CHANGELOG,
    DOCKERFILE,
    ChangeSetViolation,
    assert_allowed,
    build_change_set,
    select_base,
)
from ztools.patcher.state import PatcherState

FIX = Path(__file__).parent / "fixtures"
RS = "zt-app-5fbf9f9bdd"
OLD = "python:3.12.15-slim-bookworm@sha256:" + "1" * 64
NEW = "python:3.12.16-slim-bookworm@sha256:" + "2" * 64
NEWER = "python:3.12.17-slim-bookworm@sha256:" + "3" * 64
DOCKERFILE_TXT = f"ARG BASE_IMAGE={OLD}\n# line 2\nFROM ${{BASE_IMAGE}}\nUSER 10001\n"
T0 = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
def report():
    return json.loads((FIX / "vulnreport-old-high.json").read_text())


class FakeKube:
    def __init__(self, report):
        self.reports = [report]
        self.active = {RS}
        self.image = "docker.io/u/zt-app@" + report["report"]["artifact"]["digest"]

    def vulnerability_reports(self, ns):
        return self.reports

    def active_replicasets(self, ns, dep):
        return self.active

    def deployment_image(self, ns, dep):
        return self.image


class FakeGitHub:
    def __init__(self):
        self.files = {DOCKERFILE: DOCKERFILE_TXT, CHANGELOG: "# Security changelog\n"}
        self.branches, self.prs, self.issues, self.comments, self.labels = {}, [], [], [], {}
        self.statuses = {}  # sha -> state
        self.merged = []
        self.extra_changed_files = []

    def get_file(self, path, ref="main"):
        return self.files.get(path)

    def branch_sha(self, branch):
        return self.branches.get(branch)

    def open_autofix_prs(self):
        return [p for p in self.prs if p["state"] == "open"]

    def find_pr(self, branch, state="all"):
        return next(
            (p for p in self.prs if p["head"]["ref"] == branch and state in ("all", p["state"])),
            None,
        )

    def get_pr(self, number):
        return next(p for p in self.prs if p["number"] == number)

    def commit_files(self, branch, base, files, message):
        self.committed = dict(files)
        self.branches[branch] = "c0ffee" + "0" * 34
        return self.branches[branch]

    def compare_files(self, base, head):
        return sorted(set(self.committed) | set(self.extra_changed_files))

    def ensure_label(self, name, color, desc):
        self.labels[name] = color

    def create_pr(self, branch, title, body, labels):
        pr = {
            "number": 7 + len(self.prs),
            "state": "open",
            "title": title,
            "body": body,
            "labels": labels,
            "head": {"ref": branch, "sha": self.branches[branch]},
        }
        self.prs.append(pr)
        return pr

    def create_issue(self, title, body, labels):
        self.issues.append({"title": title, "body": body, "labels": labels})
        return {"number": 99}

    def status_for(self, sha, context):
        return self.statuses.get(sha)

    def squash_merge(self, number, sha, title):
        self.merged.append((number, sha))
        return {"sha": "merge" + "0" * 35}

    def comment(self, number, body):
        self.comments.append((number, body))

    def add_labels(self, number, labels):
        self.get_pr(number)["labels"] += labels


def clean_scan(image):
    return {"critical": 0, "high": 0} if image in (NEW, NEWER) else {"critical": 0, "high": 4}


def make(report, tmp_path, **cfg):
    kube, gh = FakeKube(report), FakeGitHub()
    em = Emitter(dry_run=True)
    p = Patcher(
        kube,
        gh,
        em,
        PatcherState(tmp_path / "p.json"),
        Config(
            candidates=[OLD, NEW, NEWER],
            kill_files=(str(tmp_path / "KILL"),),
            poll_interval=0,
            ci_timeout=0,
            rollout_timeout=0,
            **cfg,
        ),
        scan=clean_scan,
        now=lambda: T0,
        sleep=lambda s: None,
    )
    return p, kube, gh, em


def types(em):
    return [e["event"]["type"] for e in em.sent]


# -- detection -------------------------------------------------------------------------------
def test_detection_groups_packages_and_guards_namespace(report):
    fs = detect([report], {RS}, set())
    assert fs.cve_ids == ["CVE-2026-109518", "CVE-2026-84782"]
    assert len(fs.findings) == 4  # two packages per CVE
    other = copy.deepcopy(report)
    other["metadata"]["labels"]["trivy-operator.resource.namespace"] = "staging"
    assert detect([other], {RS}, set()).findings == ()
    assert detect([report], {RS}, {"CVE-2026-109518"}).cve_ids == ["CVE-2026-84782"]


def test_remediation_id_is_deterministic_and_order_independent():
    a = remediation_id(["CVE-2", "CVE-1"], OLD)
    assert a == remediation_id(["CVE-1", "CVE-2"], OLD)
    assert a.startswith("autofix-") and len(a) == len("autofix-") + 10
    assert a != remediation_id(["CVE-1", "CVE-2"], NEW)


# -- fix selection + allow-list --------------------------------------------------------------
def test_select_first_newer_clean_candidate():
    sel = select_base(OLD, [OLD, NEW, NEWER], clean_scan)
    assert sel.image == NEW and [i for i, _ in sel.tried] == [NEW]
    dirty = select_base(OLD, [OLD, NEW], lambda i: {"critical": 0, "high": 1})
    assert dirty.image is None and len(dirty.tried) == 1


def test_change_set_only_line1_and_appended_changelog():
    files = {DOCKERFILE: DOCKERFILE_TXT, CHANGELOG: "# Security changelog\n"}
    ch = build_change_set(files, NEW, "\n## entry\n")
    assert ch[DOCKERFILE].splitlines()[0] == f"ARG BASE_IMAGE={NEW}"
    assert ch[DOCKERFILE].splitlines()[1:] == DOCKERFILE_TXT.splitlines()[1:]
    assert ch[CHANGELOG].startswith("# Security changelog\n")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c.update({"Jenkinsfile": "x"}),
        lambda c: c.update({DOCKERFILE: c[DOCKERFILE].replace("USER 10001", "USER root")}),
        lambda c: c.update({CHANGELOG: "rewritten history\n"}),
    ],
)
def test_allow_list_violations_raise(mutate):
    before = {DOCKERFILE: DOCKERFILE_TXT, CHANGELOG: "# Security changelog\n"}
    after = build_change_set(before, NEW, "\n## e\n")
    mutate(after)
    with pytest.raises(ChangeSetViolation):
        assert_allowed(before, after)


# -- orchestration ---------------------------------------------------------------------------
def test_opens_one_verified_pr_and_is_idempotent(report, tmp_path):
    p, _, gh, em = make(report, tmp_path)
    assert p.run_once() == "pr-opened"
    assert len(gh.prs) == 1
    pr = gh.prs[0]
    assert pr["head"]["ref"].startswith("autofix/autofix-")
    assert (
        "CVE-2026-84782" in pr["body"] and NEW in pr["body"] and "security-autofix" in pr["labels"]
    )
    assert set(gh.committed) == {DOCKERFILE, CHANGELOG}
    assert types(em) == ["cve_detected", "pr_opened"]
    assert all(e["event"]["dataset"] == "remediation" for e in em.sent)
    assert p.run_once() == "pr-open"  # second run: no second PR, no duplicate events
    assert len(gh.prs) == 1 and types(em) == ["cve_detected", "pr_opened"]


def test_existing_branch_and_other_open_autofix_block(report, tmp_path):
    p, _, gh, _ = make(report, tmp_path)
    rid = remediation_id(["CVE-2026-109518", "CVE-2026-84782"], OLD)
    gh.branches[f"autofix/{rid}"] = "abc"
    assert p.run_once() == "branch-exists"
    gh.branches.clear()
    gh.prs.append({"number": 1, "state": "open", "head": {"ref": "autofix/other", "sha": "x"}})
    assert p.run_once() == "another-autofix-open"


def test_no_clean_candidate_opens_issue(report, tmp_path):
    p, _, gh, em = make(report, tmp_path)
    p.scan = lambda image: {"critical": 0, "high": 2}
    assert p.run_once() == "no-fix"
    assert gh.issues and "needs-human" in gh.issues[0]["labels"] and not gh.prs
    assert types(em)[-1] == "remediation_failed"
    assert p.run_once() == "cooldown"  # no retry storm


def test_diff_violation_detected_server_side(report, tmp_path):
    p, _, gh, em = make(report, tmp_path)
    gh.extra_changed_files = ["Jenkinsfile"]
    assert p.run_once() == "diff-violation" and not gh.prs


def test_kill_switch(report, tmp_path, monkeypatch):
    p, _, gh, _ = make(report, tmp_path)
    (tmp_path / "KILL").touch()
    assert p.run_once() == "killed"
    (tmp_path / "KILL").unlink()
    monkeypatch.setenv("PATCHER_ENABLED", "false")
    assert p.run_once() == "killed" and not gh.prs


def test_clean_cluster_does_nothing(report, tmp_path):
    p, kube, gh, em = make(report, tmp_path)
    kube.reports[0]["report"]["vulnerabilities"] = []
    assert p.run_once() == "clean" and not em.sent


# -- closed loop -----------------------------------------------------------------------------
def test_automerge_success_path_with_mttr(report, tmp_path):
    p, kube, gh, em = make(report, tmp_path, automerge=True)
    head = "c0ffee" + "0" * 34
    gh.statuses = {head: "success", "merge" + "0" * 35: "success"}
    # after merge: new digest running and a clean report for the new ReplicaSet
    clean = copy.deepcopy(report)
    clean["report"]["vulnerabilities"] = []
    clean["metadata"]["labels"]["trivy-operator.resource.name"] = "zt-app-new"
    clean["report"]["artifact"]["digest"] = "sha256:" + "f" * 64
    times = iter([T0])  # detection time; every later call is 9 minutes on
    p.now = lambda: next(times, T0 + timedelta(minutes=9))
    gh_squash = gh.squash_merge

    def merge_and_roll(number, sha, title):
        kube.reports, kube.active = [clean], {"zt-app-new"}
        kube.image = "docker.io/u/zt-app@sha256:" + "f" * 64
        return gh_squash(number, sha, title)

    gh.squash_merge = merge_and_roll
    assert p.run_once() == "resolved"
    assert gh.merged == [(7, head)]  # merged exactly the validated head
    assert types(em) == [
        "cve_detected",
        "pr_opened",
        "ci_passed",
        "pr_merged",
        "rollout_complete",
        "cve_resolved",
    ]
    assert em.sent[-1]["remediation"]["mttr_seconds"] == 540.0


@pytest.mark.parametrize("state", ["failure", "error", None])
def test_automerge_never_merges_without_green_ci(report, tmp_path, state):
    p, _, gh, em = make(report, tmp_path, automerge=True)
    if state:
        gh.statuses = {"c0ffee" + "0" * 34: state}
    assert p.run_once() == "failed"
    assert gh.merged == []
    assert "needs-human" in gh.prs[0]["labels"] and gh.comments
    assert types(em)[-1] == "remediation_failed"
    gh.statuses = dict.fromkeys(gh.statuses, "success")  # even a later green is left to a human
    assert p.run_once() == "needs-human"
    assert gh.merged == [] and len(gh.comments) == 1
    assert types(em).count("remediation_failed") == 1


def test_closed_pr_with_deleted_branch_does_not_block(report, tmp_path):
    p, _, gh, _ = make(report, tmp_path)
    assert p.run_once() == "pr-opened"
    gh.prs[0]["state"] = "closed"  # demo reset: PR closed and branch deleted
    gh.branches.clear()
    assert p.run_once() == "pr-opened" and len(gh.prs) == 2


def test_merge_in_flight_survives_error_and_restart(report, tmp_path):
    p, kube, gh, em = make(report, tmp_path, automerge=True)
    gh.statuses = {"c0ffee" + "0" * 34: "success"}
    real = gh.status_for

    def dies_after_merge(sha, context):
        if gh.merged:
            raise KeyboardInterrupt  # process killed while waiting for main
        return real(sha, context)

    gh.status_for = dies_after_merge
    with pytest.raises(KeyboardInterrupt):
        p.run_once()
    # restart: main already has NEW, prod still runs the vulnerable image
    gh.files[DOCKERFILE] = DOCKERFILE_TXT.replace(OLD, NEW)
    gh.status_for = lambda sha, context: "success"
    clean = copy.deepcopy(report)
    clean["report"]["vulnerabilities"] = []
    clean["metadata"]["labels"]["trivy-operator.resource.name"] = "zt-app-new"
    kube.reports, kube.active, kube.image = [clean], {"zt-app-new"}, "r@sha256:" + "f" * 64
    p2 = Patcher(
        kube,
        gh,
        em,
        PatcherState(tmp_path / "p.json"),
        p.cfg,
        scan=clean_scan,
        now=lambda: T0,
        sleep=lambda s: None,
    )
    assert p2.run_once() == "resolved"
    assert len(gh.merged) == 1 and not gh.issues and p2.state.pending == {}


def test_poll_tolerates_transient_errors():
    from ztools.patcher.wait import poll

    calls = iter([ConnectionError("reset"), None, "ok"])

    def fn():
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v

    assert poll(fn, 60, 0, sleep=lambda s: None) == "ok"


def test_head_moved_is_never_merged(report, tmp_path):
    p, _, gh, _ = make(report, tmp_path, automerge=True)
    gh.statuses = {"c0ffee" + "0" * 34: "success"}
    orig, seen = gh.get_pr, []

    def moving(number):
        seen.append(1)
        pr = copy.deepcopy(orig(number))
        if len(seen) > 1:
            pr["head"]["sha"] = "intruder"
        return pr

    gh.get_pr = moving
    gh.add_labels = lambda n, labels: orig(n)["labels"].extend(labels)
    assert p.run_once() == "failed" and gh.merged == []
