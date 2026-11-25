"""Patcher orchestration (Handout Appendix E). Dependencies are injected for unit tests."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..events import Emitter, make_event
from ..vulns import Finding, load_embargo
from . import wait
from .detect import FindingSet, detect, remediation_id
from .fix import (
    ALLOWED_PATHS,
    CHANGELOG,
    DOCKERFILE,
    build_change_set,
    changelog_entry,
    current_base,
    select_base,
    trivy_counts,
)
from .state import PatcherState

log = logging.getLogger(__name__)
CONTEXT = "jenkins/pipeline"
LABEL_AUTOFIX = "security-autofix"
LABEL_HUMAN = "needs-human"


@dataclass
class Config:
    namespace: str = "prod"
    deployment: str = "zt-app"
    candidates: list[str] = field(default_factory=list)
    embargo_file: str | None = None
    kill_files: tuple[str, ...] = ("/state/KILL", "/simulation/KILL")
    cooldown: timedelta = timedelta(minutes=30)
    automerge: bool = False
    ci_timeout: float = 20 * 60
    rollout_timeout: float = 20 * 60
    poll_interval: float = 15


class Patcher:
    def __init__(
        self,
        kube,
        gh,
        emitter: Emitter,
        state: PatcherState,
        cfg: Config,
        scan: Callable[[str], dict[str, int]] = trivy_counts,
        now: Callable[[], datetime] = lambda: datetime.now(tz=UTC),
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.kube, self.gh, self.emitter, self.state, self.cfg = kube, gh, emitter, state, cfg
        self.scan, self.now = scan, now
        self.sleep_kw = {"sleep": sleep} if sleep else {}

    # -- helpers ----------------------------------------------------------------------------
    def killed(self) -> bool:
        if os.environ.get("PATCHER_ENABLED", "true").lower() == "false":
            return True
        return any(Path(p).exists() for p in self.cfg.kill_files)

    def emit(
        self,
        type_: str,
        outcome: str,
        msg: str,
        rid: str,
        fs: FindingSet | None = None,
        **extra: Any,
    ) -> None:
        remediation = {"id": rid} | extra.pop("remediation", {})
        cve = None
        if fs and fs.findings:
            f = fs.findings[0]
            cve = {"id": ",".join(fs.cve_ids), "severity": f.severity}
        self.emitter.emit(
            make_event(
                "remediation",
                type_,
                outcome,
                "patcher",
                msg,
                remediation=remediation,
                cve=cve,
                **extra,
            )
        )
        log.info("%s [%s]: %s", type_, rid, msg)

    def _findings(self) -> FindingSet:
        reports = self.kube.vulnerability_reports(self.cfg.namespace)
        active = self.kube.active_replicasets(self.cfg.namespace, self.cfg.deployment)
        return detect(reports, active, load_embargo(self.cfg.embargo_file), self.cfg.namespace)

    # -- main step --------------------------------------------------------------------------
    def run_once(self) -> str:
        if self.killed():
            log.warning("kill switch active: patcher idle")
            return "killed"
        # A merge in flight is finished first (also after a restart): until the rollout is
        # confirmed, prod still runs the old image while main already has the new base.
        for rid, p in list(self.state.pending.items()):
            fs = FindingSet(tuple(Finding(**f) for f in p["findings"]))
            first = datetime.fromisoformat(self.state.first_seen[rid])
            return self.confirm(rid, p["number"], p["merge_sha"], fs, first)
        fs = self._findings()
        if not fs.findings:
            return "clean"
        dockerfile = self.gh.get_file(DOCKERFILE)
        base = current_base(dockerfile)
        rid = remediation_id(fs.cve_ids, base)
        now = self.now()
        is_new = rid not in self.state.first_seen
        first_seen = self.state.mark_seen(rid, now)
        if is_new:
            self.emit(
                "cve_detected",
                "unknown",
                f"{len(fs.cve_ids)} fixable HIGH+ CVE(s) on {self.cfg.namespace}/"
                f"{self.cfg.deployment}: {', '.join(fs.cve_ids)}",
                rid,
                fs,
                image={"digest": fs.image_digest},
            )
        self.state.save()
        branch = f"autofix/{rid}"

        if rid in self.state.done:
            return "already-remediated"
        # Guards (Handout P10.3): an OPEN PR or an EXISTING branch for this id. A closed,
        # unmerged PR whose branch was deleted (e.g. by simulation/reset.sh) does not block.
        pr = self.gh.find_pr(branch, state="open")
        if pr:
            if rid in self.state.failures or LABEL_HUMAN in {
                lb["name"] if isinstance(lb, dict) else lb for lb in pr.get("labels", [])
            }:
                return "needs-human"  # a failed PR is never retried automatically
            if self.cfg.automerge:
                return self.complete(rid, pr, fs, first_seen)
            return "pr-open"
        if self.gh.branch_sha(branch):
            return "branch-exists"
        if self.state.in_cooldown(rid, now, self.cfg.cooldown):
            return "cooldown"
        if self.gh.open_autofix_prs():
            return "another-autofix-open"

        before = self.scan(base)
        sel = select_base(base, self.cfg.candidates, self.scan)
        if not sel.image:
            issue = self.gh.create_issue(
                f"[needs-human] no clean base image for {', '.join(fs.cve_ids)}",
                self._issue_body(rid, fs, base, sel.tried),
                [LABEL_HUMAN, LABEL_AUTOFIX],
            )
            self.state.mark_failed(rid, now)
            self.state.save()
            self.emit(
                "remediation_failed",
                "failure",
                f"no candidate newer than {base} is free of fixable HIGH/CRITICAL; "
                f"opened issue #{issue['number']}",
                rid,
                fs,
            )
            return "no-fix"

        files = {DOCKERFILE: dockerfile, CHANGELOG: self.gh.get_file(CHANGELOG) or ""}
        entry = changelog_entry(rid, fs, base, sel.image, now.date().isoformat())
        changes = build_change_set(files, sel.image, entry)  # raises on allow-list violation
        title = (
            f"fix(security): bump base image to {sel.image.split('@')[0]} ({', '.join(fs.cve_ids)})"
        )
        head_sha = self.gh.commit_files(branch, "main", changes, title)
        changed = set(self.gh.compare_files("main", branch))
        if not changed <= ALLOWED_PATHS:  # server-side double check before opening the PR
            self.state.mark_failed(rid, now)
            self.state.save()
            self.emit(
                "remediation_failed", "failure", f"unexpected diff {sorted(changed)}", rid, fs
            )
            return "diff-violation"

        for name, color, desc in (
            (LABEL_AUTOFIX, "0e8a16", "Automated security remediation"),
            (LABEL_HUMAN, "d93f0b", "Automation stopped; needs a human"),
        ):
            self.gh.ensure_label(name, color, desc)
        after = dict(sel.tried).get(sel.image, {})
        pr = self.gh.create_pr(
            branch, title, self._pr_body(rid, fs, base, sel.image, before, after), [LABEL_AUTOFIX]
        )
        self.state.prs[rid] = pr["number"]
        self.state.save()
        self.emit(
            "pr_opened",
            "success",
            f"opened PR #{pr['number']} {branch}",
            rid,
            fs,
            remediation={"pr_number": pr["number"]},
            git={"branch": branch, "sha": head_sha[:7]},
        )
        if self.cfg.automerge:
            return self.complete(rid, self.gh.get_pr(pr["number"]), fs, first_seen)
        return "pr-opened"

    # -- P11: wait -> merge -> confirm --------------------------------------------------------
    def complete(self, rid: str, pr: dict[str, Any], fs: FindingSet, first_seen: datetime) -> str:
        number, head = pr["number"], pr["head"]["sha"]

        def ci_state():
            if self.gh.get_pr(number)["head"]["sha"] != head:
                return "superseded"  # someone pushed to the bot's branch: never ours to merge
            state = self.gh.status_for(head, CONTEXT)
            return state if state in {"success", "failure", "error"} else None

        status = (
            wait.poll(ci_state, self.cfg.ci_timeout, self.cfg.poll_interval, **self.sleep_kw)
            or "timeout"
        )
        if status != "success":
            return self._fail(
                rid, fs, number, f"CI status '{status}' on {head[:7]}; not merging (gate held)"
            )
        self.emit(
            "ci_passed",
            "success",
            f"jenkins/pipeline=success on {head[:7]}",
            rid,
            fs,
            remediation={"pr_number": number},
        )
        merged = self.gh.squash_merge(number, head, pr["title"])
        merge_sha = merged["sha"]
        self.state.pending[rid] = {
            "number": number,
            "merge_sha": merge_sha,
            "findings": [f.to_dict() for f in fs.findings],
        }
        self.state.save()
        self.emit(
            "pr_merged",
            "success",
            f"squash-merged PR #{number} as {merge_sha[:7]}",
            rid,
            fs,
            remediation={"pr_number": number},
            git={"branch": "main", "sha": merge_sha[:7]},
        )
        return self.confirm(rid, number, merge_sha, fs, first_seen)

    def confirm(
        self, rid: str, number: int, merge_sha: str, fs: FindingSet, first_seen: datetime
    ) -> str:
        main_status = wait.for_status(
            self.gh,
            merge_sha,
            CONTEXT,
            self.cfg.ci_timeout,
            self.cfg.poll_interval,
            **self.sleep_kw,
        )
        if main_status != "success":
            return self._fail(rid, fs, number, f"main pipeline for {merge_sha[:7]}: {main_status}")
        old_digest = fs.image_digest

        def rolled_and_rescanned():
            image = self.kube.deployment_image(self.cfg.namespace, self.cfg.deployment)
            if old_digest and old_digest in image:
                return None  # rollout of the fixed image not done yet
            if not self._current_report_exists():
                return None  # new ReplicaSet not scanned yet
            if set(fs.cve_ids) & set(self._findings().cve_ids):
                return None  # original CVEs still present
            return image

        image = wait.poll(
            rolled_and_rescanned, self.cfg.rollout_timeout, self.cfg.poll_interval, **self.sleep_kw
        )
        if not image:
            return self._fail(rid, fs, number, "rollout/rescan did not clear the CVEs in time")
        mttr = round((self.now() - first_seen).total_seconds(), 1)
        digest = image.split("@")[-1]
        self.emit(
            "rollout_complete",
            "success",
            f"prod now runs {digest[:19]}",
            rid,
            fs,
            image={"digest": digest},
            remediation={"pr_number": number},
        )
        self.emit(
            "cve_resolved",
            "success",
            f"{', '.join(fs.cve_ids)} absent from the new VulnerabilityReport; MTTR {mttr}s",
            rid,
            fs,
            image={"digest": digest},
            remediation={"pr_number": number, "mttr_seconds": mttr},
        )
        self.state.pending.pop(rid, None)
        self.state.done[rid] = self.now().isoformat()
        self.state.save()
        return "resolved"

    def _current_report_exists(self) -> bool:
        active = self.kube.active_replicasets(self.cfg.namespace, self.cfg.deployment)
        return any(
            r["metadata"]["labels"].get("trivy-operator.resource.name") in active
            for r in self.kube.vulnerability_reports(self.cfg.namespace)
        )

    def _fail(self, rid: str, fs: FindingSet, number: int, why: str) -> str:
        self.state.pending.pop(rid, None)
        self.state.mark_failed(rid, self.now())
        self.state.save()
        self.gh.comment(
            number,
            f"zt-patcher stopped: {why}. Labelled `{LABEL_HUMAN}`; "
            "no automatic retry (cooldown applies).",
        )
        self.gh.add_labels(number, [LABEL_HUMAN])
        self.state.mark_failed(rid, self.now())
        self.state.save()
        self.emit("remediation_failed", "failure", why, rid, fs, remediation={"pr_number": number})
        return "failed"

    # -- rendering ----------------------------------------------------------------------------
    @staticmethod
    def _cve_table(fs: FindingSet) -> str:
        rows = [
            f"| {cve} | {fl[0].severity} | {', '.join(sorted({f.package for f in fl}))} | "
            f"`{fl[0].installed}` → `{fl[0].fixed}` |"
            for cve, fl in sorted(fs.by_cve().items())
        ]
        return (
            "| CVE | Severity | Package(s) | Installed → Fixed |\n|---|---|---|---|\n"
            + "\n".join(rows)
        )

    def _pr_body(self, rid, fs, old, new, before, after) -> str:
        return f"""## Automated security remediation `{rid}`

Trivy Operator found fixable HIGH+ vulnerabilities in the running `prod/{self.cfg.deployment}`
image (`{fs.image_digest}`).

{self._cve_table(fs)}

### Change
| | Base image | Fixable CRITICAL | Fixable HIGH |
|---|---|---|---|
| before | `{old}` | {before.get("critical", "?")} | {before.get("high", "?")} |
| after  | `{new}` | {after.get("critical", "?")} | {after.get("high", "?")} |

Only `app/Dockerfile` line 1 and an appended entry in `docs/security-changelog.md` change
(allow-list enforced before push and re-checked against the server-side diff).

### Gate
This PR goes through the **same** Jenkins pipeline as any human change, in strict mode for
`autofix/*` (zero fixable HIGH/CRITICAL). The bot checks the `jenkins/pipeline` status itself and
merges only after it is green for this exact head commit, and the merged image must
still be signed, attested and admitted by Kyverno before it runs in prod.
"""

    @staticmethod
    def _issue_body(rid, fs, base, tried) -> str:
        tried_rows = "\n".join(f"| `{img}` | {c['critical']} | {c['high']} |" for img, c in tried)
        return (
            f"Remediation `{rid}`: no candidate newer than `{base}` is free of fixable "
            f"HIGH/CRITICAL vulnerabilities.\n\n{Patcher._cve_table(fs)}\n\n"
            f"| Candidate | CRITICAL | HIGH |\n|---|---|---|\n{tried_rows or '| (none) | | |'}\n\n"
            "Update `simulation/candidates.yaml` or fix manually."
        )
