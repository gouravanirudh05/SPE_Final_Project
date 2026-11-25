"""Minimal GitHub REST client for the patcher (fine-grained PAT from Vault, never logged)."""

from __future__ import annotations

import base64
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API = "https://api.github.com"
BOT_AUTHOR = {"name": "zt-patcher[bot]", "email": "zt-patcher@users.noreply.github.com"}


class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, repo: str, token: str, session: requests.Session | None = None) -> None:
        self.repo = repo
        self.s = session or requests.Session()
        # Retry idempotent reads only; writes must never be replayed blindly.
        retry = Retry(
            total=4, backoff_factor=1, allowed_methods={"GET"}, status_forcelist={502, 503, 504}
        )
        self.s.mount("https://", HTTPAdapter(max_retries=retry))
        self.s.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    # -- plumbing ---------------------------------------------------------------------------
    def _req(self, method: str, path: str, ok: tuple[int, ...] = (200, 201), **kw) -> Any:
        r = self.s.request(method, f"{API}/repos/{self.repo}{path}", timeout=30, **kw)
        if r.status_code not in ok:
            raise GitHubError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    # -- reads -------------------------------------------------------------------------------
    def get_file(self, path: str, ref: str = "main") -> str | None:
        r = self.s.get(f"{API}/repos/{self.repo}/contents/{path}", params={"ref": ref}, timeout=30)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise GitHubError(f"GET contents/{path} -> HTTP {r.status_code}")
        return base64.b64decode(r.json()["content"]).decode()

    def branch_sha(self, branch: str) -> str | None:
        r = self.s.get(f"{API}/repos/{self.repo}/git/ref/heads/{branch}", timeout=30)
        return r.json()["object"]["sha"] if r.status_code == 200 else None

    def open_autofix_prs(self) -> list[dict[str, Any]]:
        prs = self._req("GET", "/pulls", params={"state": "open", "per_page": 100})
        return [p for p in prs if p["head"]["ref"].startswith("autofix/")]

    def find_pr(self, branch: str, state: str = "all") -> dict[str, Any] | None:
        owner = self.repo.split("/")[0]
        prs = self._req("GET", "/pulls", params={"head": f"{owner}:{branch}", "state": state})
        return prs[0] if prs else None

    def get_pr(self, number: int) -> dict[str, Any]:
        return self._req("GET", f"/pulls/{number}")

    def status_for(self, sha: str, context: str) -> str | None:
        """Latest state of `context` on `sha`: pending|success|failure|error, or None."""
        statuses = self._req("GET", f"/commits/{sha}/statuses", params={"per_page": 100})
        for s in statuses:  # newest first
            if s["context"] == context:
                return s["state"]
        return None

    # -- writes ------------------------------------------------------------------------------
    def commit_files(
        self, branch: str, base_branch: str, files: dict[str, str], message: str
    ) -> str:
        """Create `branch` from `base_branch` with ONE commit containing exactly `files`."""
        base_sha = self.branch_sha(base_branch)
        if not base_sha:
            raise GitHubError(f"base branch {base_branch} not found")
        base_tree = self._req("GET", f"/git/commits/{base_sha}")["tree"]["sha"]
        tree = self._req(
            "POST",
            "/git/trees",
            json={
                "base_tree": base_tree,
                "tree": [
                    {"path": p, "mode": "100644", "type": "blob", "content": c}
                    for p, c in sorted(files.items())
                ],
            },
        )
        commit = self._req(
            "POST",
            "/git/commits",
            json={
                "message": message,
                "tree": tree["sha"],
                "parents": [base_sha],
                "author": BOT_AUTHOR,
            },
        )
        self._req("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]})
        return commit["sha"]

    def compare_files(self, base: str, head: str) -> list[str]:
        cmp = self._req("GET", f"/compare/{base}...{head}")
        return sorted(f["filename"] for f in cmp.get("files", []))

    def ensure_label(self, name: str, color: str, description: str) -> None:
        r = self.s.get(f"{API}/repos/{self.repo}/labels/{name}", timeout=30)
        if r.status_code == 404:
            self._req(
                "POST", "/labels", json={"name": name, "color": color, "description": description}
            )

    def create_pr(self, branch: str, title: str, body: str, labels: list[str]) -> dict[str, Any]:
        pr = self._req(
            "POST",
            "/pulls",
            json={
                "title": title,
                "head": branch,
                "base": "main",
                "body": body,
                "maintainer_can_modify": True,
            },
        )
        if labels:
            self._req("POST", f"/issues/{pr['number']}/labels", json={"labels": labels})
        return pr

    def create_issue(self, title: str, body: str, labels: list[str]) -> dict[str, Any]:
        return self._req("POST", "/issues", json={"title": title, "body": body, "labels": labels})

    def comment(self, number: int, body: str) -> None:
        self._req("POST", f"/issues/{number}/comments", json={"body": body})

    def add_labels(self, number: int, labels: list[str]) -> None:
        self._req("POST", f"/issues/{number}/labels", json={"labels": labels})

    def squash_merge(self, number: int, sha: str, title: str) -> dict[str, Any]:
        # `sha` pins the merge to the exact head that CI validated (no race with new pushes).
        return self._req(
            "PUT",
            f"/pulls/{number}/merge",
            json={"merge_method": "squash", "sha": sha, "commit_title": title},
        )


class DryRunMerge:
    """Wraps GitHub: everything real except the merge (Handout P11.5 --dry-run)."""

    def __init__(self, gh: GitHub) -> None:
        self._gh = gh

    def __getattr__(self, name: str):
        return getattr(self._gh, name)

    def squash_merge(self, number: int, sha: str, title: str) -> dict[str, Any]:
        raise GitHubError(f"dry-run: would squash-merge PR #{number} at {sha[:7]}; stopping")
