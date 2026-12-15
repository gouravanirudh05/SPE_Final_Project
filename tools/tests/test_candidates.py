import json

import pytest

from ztools import candidates as c

IDX = "application/vnd.oci.image.index.v1+json"


class Resp:
    def __init__(self, body=None, status=200, headers=None):
        self.body, self.status_code, self.headers = body or {}, status, headers or {}

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    """Serves a tiny registry: token endpoint, paginated tag list, manifest indexes."""

    def __init__(self, tags, require_token=True):
        self.tags, self.require_token, self.calls = tags, require_token, []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(url)
        if "token" in url and "/v2/" not in url:
            return Resp({"token": "t0k"})
        if self.require_token and (headers or {}).get("Authorization") != "Bearer t0k":
            return Resp(
                status=401,
                headers={
                    "WWW-Authenticate": 'Bearer realm="https://auth.example/token",service="reg"'
                },
            )
        if "/tags/list" in url:
            if "page=2" in url:
                return Resp({"tags": self.tags[2:]})
            return Resp(
                {"tags": self.tags[:2]},
                headers={"Link": '</v2/library/python/tags/list?page=2>; rel="next"'},
            )
        tag = url.rsplit("/", 1)[-1]
        return Resp(
            {
                "manifests": [
                    {
                        "digest": f"sha256:arm-{tag}",
                        "platform": {"os": "linux", "architecture": "arm64"},
                    },
                    {
                        "digest": f"sha256:amd-{tag}",
                        "platform": {"os": "linux", "architecture": "amd64"},
                    },
                    {
                        "digest": "sha256:att",
                        "platform": {"os": "unknown", "architecture": "unknown"},
                    },
                ]
            },
            headers={"Docker-Content-Digest": "sha256:index"},
        )


POLICY = c.parse_policy(
    {
        "sources": [
            {"image": "python", "tag_pattern": r"(?P<ver>3\.12\.\d+)-slim-bookworm", "keep": 2},
            {"image": "cgr.dev/chainguard/python", "tag": "latest-dev"},
        ]
    }
)
TAGS = [
    "3.12.9-slim-bookworm",
    "3.12.10-slim-bookworm",
    "3.12.11-slim-bookworm",
    "3.12.11-slim-trixie",
    "3.13.1-slim-bookworm",
    "latest",
]


def test_split_image():
    assert c.split_image("python") == (c.DOCKER_HUB, "library/python")
    assert c.split_image("cgr.dev/chainguard/python") == ("cgr.dev", "chainguard/python")
    assert c.split_image("myorg/app") == (c.DOCKER_HUB, "myorg/app")


def test_select_tags_orders_numerically_not_lexically():
    got = c.select_tags(TAGS, r"(?P<ver>3\.12\.\d+)-slim-bookworm", keep=10)
    assert got == ["3.12.9-slim-bookworm", "3.12.10-slim-bookworm", "3.12.11-slim-bookworm"]
    assert c.select_tags(TAGS, r"(?P<ver>3\.12\.\d+)-slim-bookworm", keep=1) == got[-1:]


def test_pick_digest_uses_platform_not_index_digest():
    manifest = FakeSession([], require_token=False).get("https://x/v2/a/manifests/t").json()
    assert c.pick_digest(manifest, "sha256:index", "linux/amd64") == "sha256:amd-t"
    with pytest.raises(c.CandidateError):
        c.pick_digest(manifest, "sha256:index", "linux/s390x")
    assert c.pick_digest({}, "sha256:single", "linux/amd64") == "sha256:single"


def test_build_authenticates_paginates_and_orders():
    session = FakeSession(TAGS)
    refs = c.build_candidates(POLICY, c.Registry(session))
    assert refs == [
        "python:3.12.10-slim-bookworm@sha256:amd-3.12.10-slim-bookworm",
        "python:3.12.11-slim-bookworm@sha256:amd-3.12.11-slim-bookworm",
        "cgr.dev/chainguard/python:latest-dev@sha256:amd-latest-dev",
    ]
    assert any("page=2" in u for u in session.calls)  # followed pagination


def test_current_base_kept_before_rebuilt_copy_of_same_tag():
    refs = ["python:3.12.11-slim-bookworm@sha256:new", "cgr.dev/x/y:t@sha256:z"]
    old = "python:3.12.11-slim-bookworm@sha256:old"
    assert c.with_current(refs, old) == [old, *refs]
    assert c.with_current(refs, refs[0]) == refs
    other = "python:3.12.1-slim-bookworm@sha256:o"
    assert c.with_current(refs, other)[0] == other
    assert c.with_current(refs, None) == refs


def test_no_matching_tags_is_an_error():
    with pytest.raises(c.CandidateError):
        c.build_candidates(POLICY, c.Registry(FakeSession(["latest"])))


@pytest.mark.parametrize(
    "bad",
    [
        {"image": "python"},
        {"image": "python", "tag": "x", "tag_pattern": "(?P<ver>1)"},
        {"image": "python", "tag_pattern": "no-group"},
    ],
)
def test_policy_validation(bad):
    with pytest.raises(c.CandidateError):
        c.parse_policy({"sources": [bad]})


def test_generate_write_check_and_idempotence(tmp_path):
    out, df = tmp_path / "candidates.yaml", tmp_path / "Dockerfile"
    df.write_text("ARG BASE_IMAGE=python:3.12.11-slim-bookworm@sha256:old\nFROM x\n")
    reg = lambda: c.Registry(FakeSession(TAGS))  # noqa: E731
    assert c.generate(POLICY, out, reg(), df, check=True) == 1  # missing file = out of date
    assert not out.exists()
    assert c.generate(POLICY, out, reg(), df) == 0
    text = out.read_text()
    assert text.startswith("# GENERATED")
    refs = c.read_existing(out)
    assert refs[1] == "python:3.12.11-slim-bookworm@sha256:old"  # kept, before rebuilt copy
    assert c.generate(POLICY, out, reg(), df, check=True) == 0
    assert c.generate(POLICY, out, reg(), df) == 0 and out.read_text() == text  # no churn


def test_registry_failure_leaves_file_untouched(tmp_path):
    out = tmp_path / "candidates.yaml"
    out.write_text("candidates: [keep-me]\n")

    class Down(FakeSession):
        def get(self, *a, **k):
            return Resp(status=503)

    with pytest.raises(c.CandidateError):
        c.generate(POLICY, out, c.Registry(Down([])))
    assert out.read_text() == "candidates: [keep-me]\n"


def test_output_is_loadable_by_the_patcher(tmp_path):
    from ztools.patcher.fix import load_candidates

    out = tmp_path / "c.yaml"
    c.generate(POLICY, out, c.Registry(FakeSession(TAGS)))
    assert load_candidates(out) == c.read_existing(out)
    json.dumps(load_candidates(out))


def test_network_errors_become_candidate_errors():
    import requests

    class Offline:
        def get(self, *a, **k):
            raise requests.ConnectionError("no route")

    with pytest.raises(c.CandidateError, match="ConnectionError"):
        c.list_tags(c.Registry(Offline()), "python")
