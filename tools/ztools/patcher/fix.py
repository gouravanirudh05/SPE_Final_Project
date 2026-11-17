"""Fix selection and the allow-listed change set (Handout P10.4-P10.5)."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

from .detect import FindingSet

DOCKERFILE = "app/Dockerfile"
CHANGELOG = "docs/security-changelog.md"
ALLOWED_PATHS = frozenset({DOCKERFILE, CHANGELOG})
ARG_PREFIX = "ARG BASE_IMAGE="


class ChangeSetViolation(RuntimeError):
    """Raised when a generated change touches anything outside the allow-list."""


def current_base(dockerfile: str) -> str:
    first = dockerfile.splitlines()[0]
    if not first.startswith(ARG_PREFIX):
        raise ChangeSetViolation(f"{DOCKERFILE} line 1 is not '{ARG_PREFIX}...': {first!r}")
    return first[len(ARG_PREFIX) :].strip()


def load_candidates(path: str | Path) -> list[str]:
    return list(yaml.safe_load(Path(path).read_text())["candidates"])


def trivy_counts(image: str) -> dict[str, int]:
    """Fixable HIGH/CRITICAL counts for an image, from the pinned Trivy."""
    trivy = shutil.which("trivy")
    if not trivy:
        raise RuntimeError("trivy binary not found on PATH")
    argv = [
        trivy,
        "image",
        "--quiet",
        "--ignore-unfixed",
        "--severity",
        "HIGH,CRITICAL",
        "--scanners",
        "vuln",
        "--format",
        "json",
        image,
    ]
    # argv is fixed; `image` comes from the reviewed candidates file, never from user input.
    out = subprocess.run(argv, check=True, capture_output=True, text=True, timeout=900)  # noqa: S603
    vulns = [
        v
        for r in json.loads(out.stdout).get("Results") or []
        for v in r.get("Vulnerabilities") or []
    ]
    return {sev.lower(): sum(v["Severity"] == sev for v in vulns) for sev in ("CRITICAL", "HIGH")}


@dataclass(frozen=True)
class Selection:
    image: str | None
    tried: list[tuple[str, dict[str, int]]]


def select_base(
    current: str, candidates: list[str], scan: Callable[[str], dict[str, int]] = trivy_counts
) -> Selection:
    """First candidate NEWER than `current` with zero fixable HIGH+CRITICAL."""
    newer = candidates[candidates.index(current) + 1 :] if current in candidates else candidates
    tried = []
    for image in newer:
        counts = scan(image)
        tried.append((image, counts))
        if counts["critical"] == 0 and counts["high"] == 0:
            return Selection(image, tried)
    return Selection(None, tried)


def bump_dockerfile(dockerfile: str, new_base: str) -> str:
    lines = dockerfile.splitlines(keepends=True)
    current_base(dockerfile)  # validates line 1
    eol = "\n" if lines[0].endswith("\n") else ""
    return "".join([f"{ARG_PREFIX}{new_base}{eol}", *lines[1:]])


def changelog_entry(rid: str, fs: FindingSet, old: str, new: str, date: str) -> str:
    rows = "\n".join(
        f"| {cve} | {fl[0].severity} | {', '.join(sorted({f.package for f in fl}))} | "
        f"{fl[0].installed} → {fl[0].fixed} |"
        for cve, fl in sorted(fs.by_cve().items())
    )
    return (
        f"\n## {date} — {rid}\n\n"
        f"Base image `{old}` → `{new}` (automated by zt-patcher).\n\n"
        "| CVE | Severity | Packages | Installed → Fixed |\n|---|---|---|---|\n"
        f"{rows}\n"
    )


def build_change_set(files: dict[str, str], new_base: str, entry: str) -> dict[str, str]:
    """Return {path: new_content}, asserting the allow-list (Handout P10.5)."""
    old_df = files[DOCKERFILE]
    new_df = bump_dockerfile(old_df, new_base)
    changes = {
        DOCKERFILE: new_df,
        CHANGELOG: files.get(CHANGELOG, "# Security changelog\n") + entry,
    }
    assert_allowed(files, changes)
    return changes


def assert_allowed(before: dict[str, str], after: dict[str, str]) -> None:
    extra = set(after) - ALLOWED_PATHS
    if extra:
        raise ChangeSetViolation(f"change set touches non-allow-listed paths: {sorted(extra)}")
    old_lines = before[DOCKERFILE].splitlines()
    new_lines = after[DOCKERFILE].splitlines()
    if old_lines[1:] != new_lines[1:] or not new_lines[0].startswith(ARG_PREFIX):
        raise ChangeSetViolation(f"{DOCKERFILE}: only line 1 (ARG BASE_IMAGE=) may change")
    old_cl = before.get(CHANGELOG, "")
    if CHANGELOG in after and not after[CHANGELOG].startswith(old_cl):
        raise ChangeSetViolation(f"{CHANGELOG}: entries may only be appended")
