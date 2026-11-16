# HANDOUT.md — Zero-Trust Supply Chain Gate with Self-Healing Vulnerability Patcher

**Course:** CSE 816 Software Production Engineering — Final Project
**Domain:** DevSecOps
**Project codename:** `zt-gate-heal`
**Audience:** An autonomous or semi-autonomous implementation agent (and the human supervising it).

> Read **Part A** fully before touching anything. Then read **Part B** (architecture). Only then start **Part C** (implementation phases), strictly in order. Each phase ends with an acceptance gate; do not start the next phase until the gate passes.

---

## Table of Contents

- **Part A — Operating Instructions for the Agent**
  - A1 Mission · A2 Ground rules · A3 Human-provided inputs · A4 Decisions already made · A5 Progress protocol · A6 Tiers
- **Part B — Architecture**
  - B1 System overview · B2 Component catalogue · B3 Trust boundaries · B4 End-to-end flows · B5 Simulated-CVE strategy · B6 Event schema · B7 Repo layout · B8 Ports and resources · B9 Tool-choice justifications
- **Part C — Implementation Phases (incremental)**
  - P0 Scaffolding · P1 App · P2 Ansible bootstrap + k3s · P3 Manual deploy + HPA · P4 ELK + log shipping · P5 Vault · P6 Jenkins baseline pipeline (**MVP checkpoint**) · P7 Pipeline security (Trivy, Syft, Cosign) · P8 Kyverno admission gate · P9 Trivy Operator + exporter · P10 Patcher (PR only) · P11 Closed loop (auto-merge) · P12 Kibana dashboards · P13 Demo, evidence, report
- **Part D — Demo Script**
- **Part E — Risk Register and Fallbacks**
- **Part F — Definition of Done**
- **Appendices** — Jenkinsfile skeleton, Kyverno policies, Logstash pipeline, Vault policies, patcher design, HPA/Deployment, JCasC

---

# PART A — OPERATING INSTRUCTIONS FOR THE AGENT

## A1. Mission

Build a complete DevOps framework that automates the SDLC for a small web service and wraps it in a **zero-trust software supply chain**:

1. **Gate (prevent):** Every commit produces a container image that is scanned (Trivy), gets an SBOM (Syft), is signed and attested (Cosign, key stored in Vault). A Kubernetes admission controller (Kyverno) **refuses** any image that is unsigned, tampered, from an unknown source, or whose attestation shows CRITICAL vulnerabilities.
2. **Healer (remediate):** A continuous scanner (Trivy Operator) detects vulnerabilities in **running** workloads. A patcher bot opens a pull request bumping the base image. The PR goes through the **same** pipeline and gate as any human commit; on success it is auto-merged and rolled out with zero downtime.
3. **Observe:** Application logs, pipeline events, admission denials, vulnerability findings and bot actions all land in the ELK Stack, with a Kibana dashboard that shows the full timeline from "CVE detected" to "fixed in production".

**Headline claim of the project:** *autonomous remediation that cannot bypass the security gate.*

### Course rubric this must satisfy (30 marks)

| Marks | Requirement | Where it is covered |
|---|---|---|
| 20 | Working project: push → Jenkins (GitHub hook trigger for GITScm polling) → test → Docker Hub → deploy → change visible on refresh → logs in ELK/Kibana | P1–P6, P4, P12 |
| 3 | Vault + Ansible roles + Kubernetes HPA | P2/P3 (roles, HPA), P5 (Vault) |
| 2 | Innovation | P10–P11 (gate-respecting self-healing loop) |
| 5 | Domain-specific (DevSecOps) | P7–P11 |
| — | Encouraged: live patching / zero downtime | P3, P11, P13 |

Required tool set: Git/GitHub, Jenkins, Docker + Docker Compose, Ansible, Kubernetes, ELK. Deviations must be justified (see B9).

## A2. Ground rules (non-negotiable)

1. **Never weaken a security control to make something pass.** Do not disable Kyverno, loosen a policy, skip a scan, or add a blanket ignore to get a green build. If a control blocks you, fix the cause or document the blocker.
2. **No secrets in Git, logs, images, or chat output.** All secrets come from Vault at runtime or from a local, git-ignored `.env`. Mask secrets in Jenkins logs. Never `echo` a token.
3. **Pin every version** (images, Helm charts, CLI tools, Jenkins plugins, Ansible collections) and record them in `VERSIONS.md`. Do not use `latest`. Cosign, Kyverno, and Trivy Operator have version-sensitive behaviour; check compatibility between them before wiring (see "VERIFY" notes).
4. **Idempotency.** Every Ansible role and script must be safely re-runnable. `make up` twice must not break anything.
5. **Incremental commits.** One commit per meaningful step, message format `feat(pN): ...`, `fix(pN): ...`, `docs(pN): ...`. Tag each completed phase `phase-N-done`.
6. **Test before declaring done.** Each phase has an acceptance gate. Run it, paste the evidence into `docs/evidence/pN/`, and only then mark the phase complete.
7. **Prefer boring and reliable over clever.** The grading emphasises a working pipeline. When two designs are equal, pick the one with fewer moving parts.
8. **Ask the human only for the items in A3.** Everything else is decided (A4) or is yours to decide and record in `docs/decisions.md`.
9. **Time-box.** If a task fails after 3 distinct, well-reasoned attempts, stop, write the failure to `PROGRESS.md`, apply the documented fallback from Part E, and continue.
10. **Verify, don't assume.** Where this handout says **VERIFY**, check the pinned version's documentation or run a quick experiment. This handout was written without access to your exact versions; field names and flags may differ.

## A3. Human-provided inputs (block until supplied)

Create `.env.example` listing these; the human copies it to `.env` (git-ignored).

| Variable | Description |
|---|---|
| `GITHUB_OWNER`, `GITHUB_REPO` | The GitHub repository that holds this project (create it empty if needed). |
| `GITHUB_PAT_JENKINS` | Fine-grained PAT: contents read, commit statuses write. |
| `GITHUB_PAT_PATCHER` | Fine-grained PAT, **this repo only**: contents RW, pull requests RW, commit statuses read. |
| `DOCKERHUB_USER` | Docker Hub username. Create a **public** repo `zt-app`. |
| `DOCKERHUB_TOKEN` | Docker Hub access token (read/write). |
| `WEBHOOK_PUBLIC_URL` | Public HTTPS URL forwarding to Jenkins (ngrok, cloudflared, or smee.io). |
| `HOST_IP` | Host LAN IP reachable from inside k3s pods (for Filebeat → Logstash). |
| `VAULT_UNSEAL_MODE` | `dev` (default) or `file`. See P5. |

Also confirm: host OS (assume Ubuntu 22.04+), `sudo` available, ≥ 16 GB RAM, ≥ 40 GB free disk.

## A4. Decisions already made (do not re-litigate)

| Topic | Decision |
|---|---|
| Cluster | **k3s** single node (lighter than minikube; ships metrics-server for HPA). |
| Where things run | Docker Compose on host: Jenkins, Vault, Elasticsearch, Logstash, Kibana, `tools` (patcher + exporter). Kubernetes: the app, Kyverno, Trivy Operator, Filebeat. |
| Admission controller | **Kyverno** (YAML policies, built-in `verifyImages` and attestation checks). |
| Signing | **Key-based Cosign** (not keyless). Private key and password in Vault; public key committed at `security/cosign.pub`. Keyless needs an OIDC identity from a supported CI provider, which a local Jenkins lacks. |
| Deploy mechanism | **Jenkins runs Ansible** (role `app_deploy`) → `kubernetes.core.k8s`. No Argo CD / Flux (scope control). |
| Patcher | Custom Python service (not Renovate) so the trigger can be a Trivy Operator report. |
| Image source | Public Docker Hub repo `docker.io/$DOCKERHUB_USER/zt-app`. |
| Thresholds | **Gate blocks CRITICAL** (build-time and admission). **Patcher reacts to HIGH or above** from runtime scans. |
| Simulated CVE | Ignore-list flip on Trivy Operator (see B5), with a patcher-side fallback. |
| Deploy reference | Images are deployed **by digest**, never by mutable tag. |
| Language | App and tools in Python 3.12 (Flask). Pipeline in declarative Jenkinsfile. |

## A5. Progress protocol

Maintain two files at the repo root, updated after every phase:

- `PROGRESS.md` — table: phase, status (`todo | doing | done | blocked`), date, commit, notes, fallback used.
- `docs/decisions.md` — append-only log of decisions with one-line rationale (feeds the final report).

After each phase, report to the human in this exact format:

```
PHASE Pn — <name> — DONE|BLOCKED
Gate results: <pass/fail per acceptance check>
Evidence: docs/evidence/pn/...
Deviations: <none | list>
Next: P(n+1)
```

## A6. Tiers (so something is always demoable)

| Tier | Phases | Outcome |
|---|---|---|
| **Tier 1 — must work** | P0–P9, P12 (basic), P13 | Full pipeline, Gate, ELK, Vault, Ansible roles, HPA, runtime scanning. Secures 20 + 3 + 5 marks. |
| **Tier 2 — should work** | P10 | Patcher opens a verified PR automatically. |
| **Tier 3 — stretch** | P11 | Auto-merge, rollout, closed loop with MTTR metric. Record a backup video of a successful run. |

---

# PART B — ARCHITECTURE

## B1. System overview

```mermaid
flowchart LR
  Dev[Developer / Patcher bot] -->|push / PR| GH[GitHub]
  GH -->|webhook: GitHub hook trigger for GITScm polling| J[Jenkins]
  subgraph Host[Docker Compose on host]
    J
    V[(Vault)]
    ES[(Elasticsearch)]
    LS[Logstash]
    KB[Kibana]
    T[tools: exporter + patcher]
  end
  J -->|AppRole| V
  J -->|build, test| J
  J -->|Trivy scan, Syft SBOM| J
  J -->|push image| DH[(Docker Hub)]
  J -->|cosign sign + attest| DH
  J -->|ansible-playbook| K8S
  subgraph K8S[k3s cluster]
    KY[Kyverno admission]
    APP[zt-app Deployment + HPA]
    TO[Trivy Operator]
    FB[Filebeat DaemonSet]
  end
  KY -->|verify sig + attestation| DH
  KY -.admits/denies.-> APP
  TO -->|VulnerabilityReports| T
  T -->|open PR| GH
  T -->|JSON events| LS
  FB -->|container logs| LS
  J -->|pipeline events| LS
  LS --> ES --> KB
```

## B2. Component catalogue

| # | Component | Location | Responsibility | Introduced |
|---|---|---|---|---|
| 1 | Demo app `zt-app` | k8s ns `prod` | Small Flask web service with a visible UI banner and structured JSON logs. | P1 |
| 2 | Ansible (roles) | host / Jenkins | Provision host, k3s, platform, and deploy the app. Modular roles. | P2–P3 |
| 3 | k3s | host | Kubernetes cluster. | P2 |
| 4 | HPA | ns `prod` | Scale app 2 → 6 on CPU. | P3 |
| 5 | ELK | compose | Log store, pipeline, UI. | P4 |
| 6 | Filebeat | k8s DaemonSet | Ship container logs to Logstash. | P4 |
| 7 | Vault | compose | Docker Hub creds, Cosign key, GitHub tokens. AppRole auth. | P5 |
| 8 | Jenkins | compose | CI/CD, configured as code (JCasC), GitHub webhook. | P6 |
| 9 | Trivy / Syft / Cosign | Jenkins image | Scan, SBOM, sign, attest. | P7 |
| 10 | Kyverno + policies | k8s | Admission gate. | P8 |
| 11 | Trivy Operator | k8s ns `trivy-system` | Continuous runtime vulnerability scanning. | P9 |
| 12 | `tools exporter` | compose | Turns VulnerabilityReports, PolicyReports and Kyverno events into JSON events for ELK. | P9 |
| 13 | `tools patcher` | compose | Detect → verify fix → PR → wait for CI → merge → confirm. | P10–P11 |
| 14 | Kibana dashboards | compose | Saved objects imported by script. | P12 |

## B3. Trust boundaries (state these in the report)

1. **The pipeline cannot change the gate.** Jenkins' Kubernetes credential (`jenkins-deployer`) is namespaced to `prod` and cannot touch Kyverno policies, cluster-scoped resources, or other namespaces. Policies are applied only by the bootstrap user via `make policies`.
2. **The patcher cannot bypass CI.** Its GitHub token can open PRs and merge, but `main` requires the `jenkins/pipeline` status check, and the patcher merges only after that check is green. Its Kubernetes credential is read-only (`tools-reader`).
3. **Secrets are short-lived on the consumer side.** Jenkins authenticates to Vault by AppRole with a read-only policy and writes secrets only to a temporary workspace directory that is wiped in `post { always }`.
4. **Only signed-by-our-key, scan-clean images run in `prod`.** Enforced at admission, independent of how the image arrived.
5. **Kyverno itself, system namespaces, and the security namespaces are excluded** from the gate to avoid deadlock.

## B4. End-to-end flows

### Flow 1 — Normal commit
1. Push to `main`. GitHub calls Jenkins' webhook.
2. Jenkins: checkout → unit tests → build → Trivy scan (fail on CRITICAL, fixable only) → Syft SBOM → push to Docker Hub → capture digest → Cosign sign (by digest) → Cosign attest (scan summary + SBOM).
3. Jenkins runs `ansible-playbook deploy.yml` with the image digest.
4. Kyverno verifies signature and attestation → admits → rolling update (zero downtime).
5. Smoke test: `GET /version` returns the new commit SHA. Refreshing the page shows the new UI banner.
6. Pipeline events and app logs reach Kibana.

### Flow 2 — Gate rejection (attack demos)
| Scenario | How it is produced | Rejected because |
|---|---|---|
| A. Unsigned image | Push an image to the repo with no signature | No valid signature |
| B. Signed with wrong key | Sign using an attacker key | Signature does not verify against our public key |
| C. Tampered after signing | Retag/overwrite a tag with a different image; deploy by tag | Digest has no signature |
| D. Signed but CRITICAL findings | Build from a deliberately old CRITICAL-laden base; sign with the real key | Attestation shows `critical > 0` |
| E. Foreign registry | Deploy `nginx:latest` into `prod` | Restrict-registry policy |

### Flow 3 — Self-healing loop

```mermaid
sequenceDiagram
  participant Sim as simulate-cve.sh
  participant TO as Trivy Operator
  participant EX as exporter
  participant P as patcher
  participant GH as GitHub
  participant J as Jenkins
  participant K as Kyverno/k3s
  participant ELK
  Sim->>TO: remove CVE from ignore list, force rescan
  TO->>TO: new VulnerabilityReport (HIGH, fix available)
  TO-->>EX: report observed
  EX->>ELK: event cve_detected
  P->>TO: read report
  P->>P: pick fixed base image, verify with Trivy
  P->>GH: open PR (Dockerfile base bump)
  P->>ELK: event pr_opened
  GH->>J: webhook (PR branch)
  J->>J: build, test, strict scan (no HIGH/CRITICAL fixable)
  J->>GH: status jenkins/pipeline = success
  P->>GH: merge PR
  GH->>J: webhook (main)
  J->>K: sign, attest, deploy by digest
  K->>K: Kyverno admits, rolling update
  TO->>TO: rescan new pods → clean
  EX->>ELK: event cve_resolved (MTTR)
```

## B5. Simulated-CVE strategy (important)

Real CVEs cannot be summoned on demand, so the demo **simulates the publication of a new CVE** deterministically:

1. **Pick an "old" base image** that has **0 CRITICAL and ≥ 1 fixable HIGH** vulnerabilities according to Trivy *today*, and a **"newer" base image** (same variant) in which those HIGH CVEs are fixed. Use `simulation/pick-base-image.sh` (P9) to compute this; **do not hardcode image tags from memory**, since CVE data changes.
2. **Freeze a "T0 snapshot":** write the HIGH/CRITICAL fixable CVE IDs of the old image to `simulation/baseline-ignore.txt`.
3. **Install Trivy Operator with that ignore list** (**VERIFY** chart value for ignore file, e.g. `trivy.ignoreFile`). Result: at T0 the cluster appears clean even though the image has known HIGH CVEs. The gate admits the image (no CRITICAL).
4. **`simulation/simulate-cve.sh`** removes the entries from the ignore ConfigMap and deletes the existing VulnerabilityReports in `prod` to force a rescan. To the system this looks exactly like a vulnerability database update publishing new CVEs against the deployed base image.
5. The patcher reacts, the loop runs, the fix rolls out.

**Fallback (patcher-side embargo):** if the Operator's ignore file proves unreliable, put the CVE IDs in `simulation/embargo.txt`, mounted into the patcher and exporter; both treat embargoed CVEs as invisible until `simulate-cve.sh --fallback` empties that file. Less authentic, fully deterministic. Record usage in `docs/decisions.md`.

**Last-resort fallback:** `patcher simulate --report simulation/fixtures/vulnreport-high.json` replays a captured VulnerabilityReport.

## B6. Event schema (ECS-like JSON)

Every component emits JSON events with this shape (extra fields allowed). Logstash routes by `event.dataset`.

```json
{
  "@timestamp": "2026-01-01T12:00:00Z",
  "event": { "dataset": "pipeline|security|remediation|app",
             "type": "stage_start|stage_end|build_result|image_signed|admission_denied|cve_detected|cve_resolved|pr_opened|ci_passed|pr_merged|rollout_complete|remediation_failed",
             "outcome": "success|failure|unknown" },
  "service": { "name": "jenkins|kyverno|trivy-operator|patcher|zt-app" },
  "git": { "sha": "abc1234", "branch": "main" },
  "image": { "repo": "docker.io/user/zt-app", "tag": "abc1234", "digest": "sha256:..." },
  "cve": { "id": "CVE-XXXX-YYYY", "severity": "HIGH", "package": "libfoo", "installed": "1.0", "fixed": "1.1" },
  "remediation": { "id": "autofix-<hash>", "mttr_seconds": 0, "pr_number": 0 },
  "message": "human readable"
}
```

Index names: `spe-app-*`, `spe-pipeline-*`, `spe-security-*`, `spe-remediation-*`. Kibana data view: `spe-*`.

App logs (one JSON object per line on stdout): `ts, level, msg, method, path, status, latency_ms, request_id, version`.

## B7. Repository layout

```
zt-gate-heal/
├── HANDOUT.md                # this file
├── PROGRESS.md  VERSIONS.md  Makefile  .env.example  .gitignore
├── Jenkinsfile
├── app/
│   ├── src/ (app.py, templates/index.html, logging_conf.py)
│   ├── tests/ (test_app.py)
│   ├── requirements.txt  requirements-dev.txt
│   └── Dockerfile            # first line: ARG BASE_IMAGE=<pinned tag>  (patcher edits this line)
├── ansible/
│   ├── ansible.cfg  requirements.yml
│   ├── inventory/hosts.yml   group_vars/all.yml
│   ├── playbooks/ (site.yml, deploy.yml, policies.yml, teardown.yml)
│   └── roles/
│       ├── common/  docker/  k3s/  kube_access/
│       ├── compose_stack/   vault_bootstrap/   filebeat/
│       ├── kyverno/  kyverno_policies/  trivy_operator/
│       └── app_deploy/ (templates: deployment, service, hpa, pdb, namespace)
├── compose/
│   ├── docker-compose.yml
│   ├── jenkins/ (Dockerfile, plugins.txt, casc/jenkins.yaml)
│   ├── logstash/pipeline/ (00-inputs.conf, 10-filters.conf, 90-outputs.conf)
│   ├── elasticsearch/  kibana/
│   └── vault/ (config.hcl, policies/*.hcl)
├── k8s/
│   ├── kyverno-policies/ (verify-signature.yaml, restrict-registry.yaml, ...)
│   ├── tests/ (kyverno test fixtures)
│   ├── trivy-operator-values.yaml
│   ├── filebeat.yaml
│   └── rbac/
├── security/ (cosign.pub, README.md)
├── simulation/ (candidates.yaml, baseline-ignore.txt, embargo.txt,
│                pick-base-image.sh, simulate-cve.sh, reset.sh, fixtures/)
├── tools/                    # python package "ztools"
│   ├── pyproject.toml  Dockerfile
│   ├── ztools/ (cli.py, exporter.py, patcher/{detect,fix,github,wait,state}.py, vault.py, events.py)
│   └── tests/
├── demo/ (00-reset.sh, 01-normal-change.sh, 02-attack-unsigned.sh, 03-attack-wrongkey.sh,
│          04-attack-tampered.sh, 05-attack-critical.sh, 06-attack-foreign.sh,
│          07-simulate-cve.sh, zero-downtime-check.sh, run-all.sh)
├── elk/kibana/ (dashboards.ndjson, import.sh)
└── docs/ (architecture.md, decisions.md, report-outline.md, evidence/pN/)
```

## B8. Ports and resource budget

| Service | Port(s) | Approx. RAM |
|---|---|---|
| Jenkins | 8080 (UI), 50000 | 1.0 GB |
| Vault | 8200 | 0.1 GB |
| Elasticsearch | 9200 (heap `-Xms512m -Xmx512m`) | 1.0 GB |
| Logstash | 5044 (beats), 8085 (HTTP JSON) | 0.6 GB |
| Kibana | 5601 | 0.6 GB |
| tools (exporter + patcher) | — | 0.2 GB |
| k3s + system | 6443 | 1.5 GB |
| Kyverno | — | 0.5 GB |
| Trivy Operator + scan jobs | — | 0.5 GB |
| App (2–6 replicas) | NodePort **30080** | 0.2–0.6 GB |
| **Total** | | **≈ 6–7 GB** (16 GB host recommended) |

Mind Docker Hub anonymous pull rate limits: log in with the token on the host and in Jenkins, and use an `imagePullSecret` if limits bite.

## B9. Tool-choice justifications (copy into the report)

| Choice | Why | Trade-off acknowledged |
|---|---|---|
| Kyverno over OPA Gatekeeper | Native `verifyImages` + attestation conditions in YAML; no Rego needed for signature checks. | Less expressive than Rego for exotic policy. |
| Key-based Cosign over keyless | Keyless needs a trusted OIDC issuer (GitHub Actions etc.); local Jenkins has none. Key-based lets Vault custody the key, strengthening the secrets story. | Key management burden; no transparency-log identity binding (Rekor upload disabled for the local setup, **VERIFY**). |
| k3s over minikube | Lower footprint, bundled metrics-server, simple install via Ansible. | Fewer addons out of the box. |
| Custom patcher over Renovate | Trigger is a runtime Trivy Operator report, which Renovate cannot consume. | More code to maintain. |
| Jenkins + Ansible deploy over Argo CD/Flux | Matches course toolset; fewer components. | Not pull-based GitOps. |
| Vault dev vs file mode | Dev mode is simplest; file storage mode with manual unseal is more realistic. | Dev mode loses data on restart; document it. |
| Docker socket mounted into Jenkins | Simplest image builds. | Privileged; acceptable for a local lab, stated as a risk. |

---

# PART C — IMPLEMENTATION PHASES

Each phase has: **Objective · Tasks · Deliverables · Acceptance gate · Evidence · Pitfalls**.

---

## P0 — Scaffolding and guard rails

**Objective:** Repository skeleton, tooling checks, reproducible entry points.

**Tasks**
1. Create the repo layout from B7 (empty dirs with `.gitkeep`). Add `.gitignore` (`.env`, `*.key`, `kubeconfig*`, `__pycache__`, `docs/evidence/**/*.secret`).
2. Write `.env.example` from A3. Write `VERSIONS.md` (table: tool, pinned version, where used).
3. `Makefile` with targets (stubs allowed now, filled in later): `doctor`, `up`, `down`, `bootstrap`, `policies`, `deploy`, `demo`, `reset`, `test`, `lint`.
4. `make doctor` checks: `git docker "docker compose" python3 ansible kubectl helm jq curl make` exist and Docker is running; prints versions.
5. Add pre-commit hooks (or a `make lint` target): `ansible-lint`, `yamllint`, `shellcheck`, `ruff`, and a secret scanner (`gitleaks` or `detect-secrets`).
6. Push to GitHub; confirm `main` exists.

**Deliverables:** repo skeleton, `PROGRESS.md`, `VERSIONS.md`, `docs/decisions.md`.

**Acceptance gate**
- `make doctor` exits 0.
- `make lint` exits 0 on the skeleton.
- `git push` succeeded; repo visible on GitHub.

**Pitfalls:** don't commit `.env`; verify with `git status` and a scanner run.

---

## P1 — Demo application, tests, container, Compose

**Objective:** A tiny, testable, containerised web service whose UI change is visible on refresh.

**Tasks**
1. `app/src/app.py` (Flask):
   - `GET /` → HTML page showing **banner text**, `APP_VERSION` (commit SHA, injected at build time via `--build-arg GIT_SHA` → `ENV APP_VERSION`), hostname (pod name).
   - `GET /version` → `{"version": "<sha>", "banner": "<text>"}`.
   - `GET /healthz` → `200 ok`.
   - `POST /api/echo` → echoes JSON (to generate traffic).
   - `GET /load?ms=200` → burns CPU for N ms (used for HPA demos; cap the maximum).
2. Structured JSON logging per request (fields in B6). Log to stdout only.
3. Banner text lives in `app/src/templates/index.html` (so a one-line commit visibly changes the UI).
4. Tests with pytest: root returns 200 and contains version; `/healthz`; `/version` schema; `/api/echo` round trip; log line is valid JSON (capture with `caplog`).
5. `app/Dockerfile`:
   - Line 1: `ARG BASE_IMAGE=<pinned python slim tag>`. This exact line is edited by the patcher later; keep it a single `ARG BASE_IMAGE=...` line. For now use a recent slim tag; P9 will switch to the "old" base.
   - Multi-stage, non-root user (UID ≥ 10000), `PYTHONUNBUFFERED=1`, gunicorn entrypoint, `HEALTHCHECK` optional, no build tools in the final stage.
6. `compose/docker-compose.dev.yml` (temporary, for P1 only): run the app on `localhost:5000`.

**Deliverables:** working app, ≥ 5 passing tests, Dockerfile.

**Acceptance gate**
- `pytest` passes.
- `docker build -t zt-app:dev --build-arg GIT_SHA=$(git rev-parse --short HEAD) app/` succeeds.
- `curl localhost:5000/version` returns the SHA; container logs are valid JSON lines (`docker logs ... | jq .`).
- Container runs as non-root (`docker run --rm zt-app:dev id`).

**Pitfalls:** keep the app small; resist features. `/load` must be bounded to avoid self-DoS.

---

## P2 — Ansible bootstrap and k3s (modular roles)

**Objective:** One command provisions the host and a working Kubernetes cluster via Ansible roles.

**Tasks**
1. `ansible/ansible.cfg`, `inventory/hosts.yml` (localhost, `connection: local`), `group_vars/all.yml` (versions, ports, `host_ip`, `dockerhub_user`, namespaces).
2. `requirements.yml`: collections `kubernetes.core`, `community.docker`, `community.general`, `community.hashi_vault` (pin versions).
3. Roles (each with `tasks/`, `defaults/`, `handlers/` as needed, a `README.md`, and tags):
   - `common`: packages (`jq`, `curl`, `git`, `python3-pip`), `kubernetes` Python lib, kernel params if needed.
   - `docker`: install/verify Docker engine + compose plugin.
   - `k3s`: install pinned k3s, **disable Traefik** (not needed) or keep if you plan Ingress; add `--tls-san host.docker.internal` and the host IP so containers can reach the API; export admin kubeconfig to `~/.kube/zt-admin.yaml`.
   - `kube_access`: create namespaces `prod`, `security`; label `prod` with `zt-gate=enforced`; create ServiceAccounts and **scoped** kubeconfigs:
     - `jenkins-deployer` (ns `prod` only: deployments, services, hpa, pdb, configmaps, pods read, rollout status).
     - `tools-reader` (cluster-wide **read-only**: `vulnerabilityreports`, `clustervulnerabilityreports`, `policyreports`, `clusterpolicyreports`, `events`, pods get/list).
     - Write kubeconfigs to `.secrets/` (git-ignored) with server `https://host.docker.internal:6443`.
4. `playbooks/site.yml` composes the roles; use tags (`-t docker`, `-t k3s`, ...).
5. `make bootstrap` runs `ansible-playbook playbooks/site.yml`.

**Acceptance gate**
- `make bootstrap` succeeds; a second run reports `changed=0` for stable tasks.
- `kubectl --kubeconfig ~/.kube/zt-admin.yaml get nodes` → Ready; `kubectl top nodes` works (metrics-server).
- With the `jenkins-deployer` kubeconfig: `kubectl -n prod get pods` works; `kubectl get ns`, `kubectl -n kube-system get pods` and `kubectl -n prod create clusterrole x` are **denied** (`kubectl auth can-i` evidence).
- `ansible-lint` passes.

**Pitfalls:** `host.docker.internal` on Linux needs `extra_hosts: ["host.docker.internal:host-gateway"]` in Compose. TLS SAN must include the hostname you use.

---

## P3 — Manual deploy via Ansible, HPA, zero downtime

**Objective:** Prove the deploy path and scalability **without Jenkins** yet.

**Tasks**
1. Role `app_deploy` with Jinja templates:
   - `Namespace` (already labelled) / `Deployment`: replicas 2, `RollingUpdate` (`maxUnavailable: 0`, `maxSurge: 1`), readiness probe (`/healthz`), liveness probe, **CPU/memory requests and limits** (required for HPA), `securityContext` (non-root, `readOnlyRootFilesystem: true`, drop all capabilities, `seccompProfile: RuntimeDefault`), env `APP_VERSION`, image **by digest** `{{ image_ref }}`, `terminationGracePeriodSeconds` and a short `preStop` sleep.
   - `Service` NodePort 30080.
   - `HorizontalPodAutoscaler`: min 2, max 6, target CPU 50 %.
   - `PodDisruptionBudget`: `minAvailable: 1`.
2. Task: apply, then wait for `rollout status` with timeout; fail the play if not ready.
3. `playbooks/deploy.yml` takes `-e image_ref=docker.io/<user>/zt-app@sha256:...`.
4. Manually build/push once (temporary, unsigned) to Docker Hub and deploy with the playbook. (Kyverno is not installed yet, so this is allowed. After P8, manual unsigned deploys will fail by design.)
5. `demo/zero-downtime-check.sh`: loops `curl -s -o /dev/null -w "%{http_code}"` against the NodePort every 100 ms for the duration of a rollout; prints counts per status code; non-200 count must be 0.
6. `demo/hpa-load.sh`: generate load against `/load` and show `kubectl get hpa -w` scaling up, then down.

**Acceptance gate**
- `http://<host>:30080` renders the page.
- Changing the banner, rebuilding, and redeploying shows the new banner on refresh.
- `zero-downtime-check.sh` during a rollout: 0 non-200 responses.
- HPA scales above 2 replicas under load.

**Pitfalls:** HPA shows `<unknown>` if requests are missing or metrics-server is not ready.

---

## P4 — ELK stack and log shipping

**Objective:** Application logs visible in Kibana.

**Tasks**
1. `compose/docker-compose.yml` services (pin versions, same Elastic version across the three): `elasticsearch` (single-node, `ES_JAVA_OPTS=-Xms512m -Xmx512m`, security disabled for the lab — record this in `decisions.md`; named volume), `logstash`, `kibana`. Healthchecks on each. Network `zt-net`.
2. Logstash pipeline files:
   - `00-inputs.conf`: `beats { port => 5044 }` and `http { port => 8085 codec => json }` (the HTTP input receives pipeline/exporter/patcher events).
   - `10-filters.conf`: for beats events from namespace `prod`, parse `message` as JSON into the top level (`json { skip_on_invalid_json => true }`); set `[@metadata][dataset]` from `event.dataset` (default `app` for beats, otherwise from the payload); drop noisy health-check logs (optional).
   - `90-outputs.conf`: Elasticsearch output with `index => "spe-%{[@metadata][dataset]}-%{+YYYY.MM.dd}"`.
3. Ansible role `filebeat`: DaemonSet (via manifest) with `filestream`/container input, `add_kubernetes_metadata`, output to `logstash:5044` on `{{ host_ip }}`; tolerations as needed. Exclude `kube-system` noise; include `prod`, `kyverno`, `trivy-system`.
4. Role `compose_stack` brings the compose stack up idempotently (`community.docker.docker_compose_v2`).
5. Kibana: create data view `spe-*` (via API in `elk/kibana/import.sh`).

**Acceptance gate**
- `curl localhost:9200/_cluster/health` is green/yellow.
- Generate traffic: `for i in $(seq 50); do curl -s :30080/ >/dev/null; done` → documents appear in `spe-app-*` with parsed fields (`status`, `latency_ms`, `kubernetes.pod.name`).
- Kibana Discover shows live app logs.
- Post a test event: `curl -XPOST :8085 -H 'content-type: application/json' -d '{"event":{"dataset":"pipeline","type":"test"},"message":"hello"}'` → lands in `spe-pipeline-*`.

**Pitfalls:** `vm.max_map_count=262144` for Elasticsearch (set in `common` role). Beats → Logstash version compatibility. Filebeat reaching the host IP from pods.

---

## P5 — Vault (secrets, AppRole, policies)

**Objective:** No secret lives in Git or Jenkins job config; Jenkins and the patcher fetch them from Vault.

**Tasks**
1. Add `vault` to Compose (pinned). Mode per `VAULT_UNSEAL_MODE`: `dev` (root token from `.env`, in-memory; simple) or `file` (init + unseal handled by `vault_bootstrap`, unseal keys saved to `.secrets/` git-ignored). State the trade-off in `decisions.md`.
2. Role `vault_bootstrap` (idempotent, uses `community.hashi_vault` or the CLI):
   - Enable KV v2 at `secret/`.
   - Write secrets: `secret/zt/dockerhub` (`username`, `token`), `secret/zt/github-jenkins` (`token`), `secret/zt/github-patcher` (`token`), `secret/zt/cosign` (`private_key`, `password`).
   - **Generate the Cosign key pair** on first run (`cosign generate-key-pair` in a temp dir with a random password), store the private key + password in Vault, write the public key to `security/cosign.pub` (committed), then shred local private key files.
   - Enable AppRole; create roles `jenkins` and `patcher` with policies (Appendix D): Jenkins can read dockerhub, github-jenkins, cosign; patcher can read github-patcher only. Short token TTLs.
   - Write `role_id`/`secret_id` for each to `.secrets/` (to be loaded into Jenkins credentials in P6 and the tools container in P10).
3. Document how to rotate: re-run bootstrap with `-e rotate=true`.

**Acceptance gate**
- With the `jenkins` AppRole token: reading `secret/zt/cosign` works; reading `secret/zt/github-patcher` is **denied**.
- With the `patcher` AppRole token: the reverse.
- `git grep -I -E 'dckr_pat|ghp_|github_pat_|BEGIN (ENCRYPTED )?COSIGN'` returns nothing.
- `security/cosign.pub` exists and is committed.

**Pitfalls:** Vault dev mode loses data on restart, so `make up` must re-seed (bootstrap must be idempotent and complete).

---

## P6 — Jenkins: baseline CI/CD pipeline (MVP CHECKPOINT)

**Objective:** The **mandatory 20-mark workflow** works end to end, before any security layering.

**Tasks**
1. `compose/jenkins/Dockerfile`: pinned LTS Jenkins + tools: Docker CLI, `kubectl`, `ansible` + collections + `kubernetes` Python lib, `vault` CLI, `jq`, `python3`, `pytest`. (Trivy/Syft/Cosign are added in P7.) Pinned plugin list in `plugins.txt` (git, github, workflow-aggregator, configuration-as-code, job-dsl, credentials-binding, junit, timestamps, ws-cleanup).
2. Compose: mount `/var/run/docker.sock`, the `jenkins-deployer` kubeconfig (read-only), `extra_hosts` for `host.docker.internal`; named volume for `JENKINS_HOME`.
3. **JCasC** (`casc/jenkins.yaml`, Appendix G): disable setup wizard, create admin from env, global env (`DH_USER`, `VAULT_ADDR`, `IMAGE_REPO`), credentials from env (`vault-role-id`, `vault-secret-id`), and a **pipeline job** `zt-gate-heal` defined with Job DSL:
   - SCM: the GitHub repo, branch specifiers `*/main` and `*/autofix/*`.
   - **Trigger: "GitHub hook trigger for GITScm polling"** (`githubPush()`).
   - Script path `Jenkinsfile`.
4. Webhook: start the tunnel; add GitHub webhook `POST <WEBHOOK_PUBLIC_URL>/github-webhook/` (content type JSON, push events). Fallback if no tunnel: `pollSCM('H/2 * * * *')`. Note this in `decisions.md` if used.
5. Baseline `Jenkinsfile` (stages): `Checkout` → `Unit tests` (+ JUnit) → `Build image` (tag = short SHA, `--build-arg GIT_SHA`) → `Push` (login via Vault-sourced creds; **main only**; capture digest with `docker inspect --format '{{index .RepoDigests 0}}'` or `skopeo`/`crane` equivalent) → `Deploy` (`ansible-playbook deploy.yml -e image_ref=<repo>@<digest>`, **main only**) → `Smoke test` (poll `/version` until it equals the SHA, timeout 120 s) → `post`: emit pipeline events to Logstash `:8085`, set GitHub commit status `jenkins/pipeline`.
   - Fetch secrets from Vault inside a `withEnv`/shell block; write only to a temp dir; mask output; `post { always { cleanup } }`.
6. Branch behaviour: non-`main` branches run test+build only (no push, no deploy). `autofix/*` get stricter scanning in P7.

**Acceptance gate (MVP demo)**
1. Edit the banner text → commit → push to `main`.
2. Jenkins build starts **automatically** (webhook), logs show: tests pass → image pushed (digest visible on Docker Hub) → Ansible deploy → smoke test passes.
3. Browser refresh at `:30080` shows the new banner and new version SHA.
4. Pipeline events visible in Kibana (`spe-pipeline-*`), app logs in `spe-app-*`.
5. A failing unit test makes the pipeline fail **before** build/push/deploy.

**Evidence:** screenshots of Jenkins stage view, Docker Hub tag, browser before/after, Kibana Discover. Tag `phase-6-done` and `mvp`.

**Pitfalls:** Groovy string interpolation of secrets leaks them; use single-quoted `sh` and environment variables. Jenkins container needs the Docker group/socket permissions. Make sure the `jenkins-deployer` kubeconfig works from inside the container.

---

## P7 — Pipeline security: Trivy, Syft, Cosign sign + attest

**Objective:** Every `main` build yields an image that is scanned, has an SBOM, is signed, and carries an attestation of its scan result.

**Tasks**
1. Add pinned `trivy`, `syft`, `cosign` to the Jenkins image. **VERIFY** the Cosign major version's CLI flags and its compatibility with the Kyverno version you will install in P8; pin Cosign to a version the chosen Kyverno release can verify.
2. Extend the `Jenkinsfile` after `Build image` (scan before push so a failing image is never published):
   - **Trivy scan:** `trivy image --ignore-unfixed --severity HIGH,CRITICAL --format json -o trivy.json <local image>`. Then `--exit-code 1 --severity CRITICAL` gate (build fails on fixable CRITICAL). Archive `trivy.json`.
   - **Scan summary:** `jq` → `scan-summary.json`: `{"scanner":"trivy","critical":N,"high":N,"image":"...","gitSha":"...","time":"..."}`. Counts must come from the actual report, not hardcoded.
   - **Syft SBOM:** `syft <image> -o spdx-json=sbom.spdx.json`. Archive.
   - After push (digest known): **Cosign sign** `cosign sign --key <file> --yes <repo>@<digest>`; **attest** the scan summary with predicate type `https://zt-gate.local/scan-summary/v1` and the SBOM with `--type spdxjson`. Use `COSIGN_PASSWORD` from Vault via env. For the local setup disable transparency-log upload (**VERIFY** flag name, e.g. `--tlog-upload=false`) and mirror this in Kyverno policy.
   - **Pre-flight verify:** `cosign verify --key security/cosign.pub <repo>@<digest>` and `cosign verify-attestation --type <uri> ...` must pass before `Deploy`.
3. **Strict mode for `autofix/*` branches:** additionally require *zero fixable HIGH or CRITICAL* in the scan (this is what proves the patch fixed the issue). Normal `main` builds stay at CRITICAL-only.
4. Emit events: `build_result`, `image_signed` with digest and counts.

**Acceptance gate**
- Build output shows scan counts; artifacts `trivy.json`, `scan-summary.json`, `sbom.spdx.json` archived.
- `cosign verify --key security/cosign.pub docker.io/<user>/zt-app@<digest>` succeeds from the host.
- `cosign verify-attestation` shows the scan summary payload (decode and inspect).
- Temporarily building from a CRITICAL-laden base (on a scratch branch, not `main`) fails the pipeline at the scan gate; nothing is pushed.

**Pitfalls:** Scanning the *pushed* digest vs. the local image can differ in rare cases; sign by digest only. Cosign needs registry credentials (login first). Never print `COSIGN_PASSWORD`.

---

## P8 — Kyverno admission gate

**Objective:** The cluster refuses anything that is not signed, scan-clean, and from our repository.

**Tasks**
1. Role `kyverno`: Helm install, pinned chart, namespace `kyverno`, **admission controller replicas ≥ 1** (3 for HA if resources allow), resource requests set. **VERIFY** CRD/API versions for your chart.
2. Role `kyverno_policies` applies `k8s/kyverno-policies/*.yaml` using the admin kubeconfig only (`make policies`):
   - `verify-signature-and-scan` (Appendix B): verifies signature against the committed public key, mutates tags to digests, requires the scan-summary attestation with `critical == 0`. Scope: namespaces labelled `zt-gate=enforced`.
   - `restrict-image-source`: in `prod`, every container image must match `docker.io/<user>/zt-app*`.
   - Optional hardening: `disallow-latest-tag`, `require-non-root`, `require-resource-limits`.
3. **Rollout order:** install with `validationFailureAction: Audit`, confirm that the legitimate pipeline deploy passes and reports are clean, **then** switch to `Enforce`. Record both in evidence.
4. Policy unit tests: `kyverno test k8s/tests/` with fixtures (good pod, bad registry pod) for the policies that can be tested offline; signature checks need a live check and are covered by the demo scripts.
5. Demo attack scripts (each prints the Kyverno denial message and exit code; each must be **deterministic**):
   - `02-attack-unsigned.sh`: build a tiny variant, push as `zt-app:unsigned`, `kubectl run` in `prod` using the admin kubeconfig → denied.
   - `03-attack-wrongkey.sh`: generate a throwaway key, sign, deploy → denied.
   - `04-attack-tampered.sh`: take the legitimate signed tag, overwrite it with a different image, deploy by tag → denied (digest unsigned).
   - `05-attack-critical.sh`: build from a CRITICAL-laden base, sign with the **real** key (key fetched from Vault by the script, to prove the attestation—not the signature—blocks it) with the truthful scan summary → denied by the attestation condition.
   - `06-attack-foreign.sh`: `nginx:latest` in `prod` → denied by `restrict-image-source`.
6. Failure policy: `failurePolicy: Fail` for security; document the availability trade-off and keep Kyverno replicas healthy. Exclude `kube-system`, `kyverno`, `trivy-system`, `security` namespaces.

**Acceptance gate**
- Normal pipeline deploy still succeeds (admitted; pods running by digest).
- All five attack scripts produce a **denied** result with a readable message naming the violated rule.
- Cluster state is unchanged after each attack (`kubectl -n prod get pods` same set).
- Jenkins' `jenkins-deployer` cannot modify or delete policies (`kubectl auth can-i delete clusterpolicy` → no).

**Pitfalls:** Kyverno must reach Docker Hub to verify; rate limits and DNS inside the cluster matter. Public key formatting inside YAML (indentation) is a classic failure. Do not apply `Enforce` before Audit is clean, or you will lock out your own deploys.

---

## P9 — Trivy Operator, simulated-CVE setup, exporter

**Objective:** Runtime vulnerability scanning of the deployed workload, a deterministic "new CVE" trigger, and security events flowing to ELK.

**Tasks**
1. **Pick base images** with `simulation/pick-base-image.sh`:
   - Input: `simulation/candidates.yaml` — ordered list of candidate base images (oldest → newest) for the same variant, which *you* assemble by listing available tags on Docker Hub.
   - For each, run Trivy (`--ignore-unfixed --severity HIGH,CRITICAL --format json`), store per-image CRITICAL/HIGH counts and IDs under `simulation/scan-results/`.
   - Choose **OLD** = an image with 0 CRITICAL and ≥ 1 fixable HIGH, and **NEW** = the nearest newer candidate with 0 HIGH+CRITICAL fixable. Write `simulation/selection.json` and `simulation/baseline-ignore.txt` (HIGH/CRITICAL IDs of OLD). If no suitable pair exists, widen the candidate list; as a fallback use the Operator-independent embargo approach (B5).
2. Set `ARG BASE_IMAGE=<OLD>` in `app/Dockerfile`; push; the pipeline builds, scans (CRITICAL = 0 → passes), signs, attests, deploys. Confirm Kyverno admits it.
3. Role `trivy_operator`: Helm install (pinned) in `trivy-system` with `k8s/trivy-operator-values.yaml`:
   - Target namespace: `prod` only.
   - Short **report TTL** (e.g., 5–10 min) so rescans occur quickly in the demo (**VERIFY** the value name, e.g. `operator.scannerReportTTL`).
   - Ignore file populated from `simulation/baseline-ignore.txt` (**VERIFY** the value name, e.g. `trivy.ignoreFile`).
   - `ignoreUnfixed: true`.
4. `simulation/simulate-cve.sh`: (a) empties the ignore ConfigMap entries (patch the ConfigMap/helm upgrade with empty ignore), (b) deletes VulnerabilityReports in `prod` to force rescan, (c) emits event `{"event":{"type":"cve_published_simulated"}}` to Logstash, (d) `--fallback` flag empties `simulation/embargo.txt` instead. `simulation/reset.sh` restores baseline (ignore list repopulated, `Dockerfile` back to OLD via git revert helper, redeploy) so the demo is repeatable.
5. `tools/` Python package `ztools` (Dockerfile, `pyproject.toml`), command `ztools exporter`:
   - Uses `tools-reader` kubeconfig. Polls/watches `VulnerabilityReport` objects (`aquasecurity.github.io`), `PolicyReport`/`ClusterPolicyReport` (`wgpolicyk8s.io`) and Kubernetes `Events` related to Kyverno.
   - Emits events per B6: `cve_detected` (one per CVE/image, de-duplicated), `cve_resolved` (CVE disappeared from the new report), `admission_denied` (from Kyverno events/reports).
   - **Empirically determine where Kyverno denials surface** (Kubernetes events, policy/admission reports, Kyverno controller logs) and implement the exporter against the real behaviour. Fallback: the demo scripts also emit `admission_denied` events client-side, tagged `source: client`.
   - Posts to Logstash HTTP input; retries with backoff; never crashes on API errors.
6. Add `exporter` to Compose. Add unit tests for event mapping with fixture JSON.

**Acceptance gate**
- Before simulation: `kubectl -n prod get vulnerabilityreports` exists; zero HIGH/CRITICAL shown (ignore list active), app healthy.
- Run `simulate-cve.sh`: within the TTL window the report shows HIGH vulnerabilities with `fixedVersion` populated.
- Kibana (`spe-security-*`) shows `cve_detected` events with `cve.id`, `severity`, `image.digest`.
- Denials from P8 attack scripts appear as `admission_denied` in `spe-security-*`.
- `reset.sh` brings the system back to baseline, and the sequence is repeatable twice.

**Pitfalls:** Operator scan jobs take time and memory; first scans are slow. Config changes may not trigger rescans, hence the explicit report deletion. Trivy DB download needs internet from the cluster.

---

## P10 — Patcher (Tier 2): detect → verify → open PR

**Objective:** The bot reliably opens a **correct, verified** PR. Merge remains manual in this phase.

**Design (see Appendix E):** `ztools patcher once|watch|simulate`.

**Tasks**
1. Auth: AppRole login to Vault (`patcher` role) at start-up → GitHub token. Never log it.
2. **Detect:** read VulnerabilityReports for `prod` workloads; collect findings with severity ≥ HIGH, `fixedVersion` non-empty, not embargoed. Group into a `finding set`; compute `remediation_id = "autofix-" + sha1(sorted CVE IDs + current base image)[:10]`. Emit `cve_detected` (if the exporter has not).
3. **Idempotency/guards:** skip if an open PR or branch with that id exists; skip if the last attempt for this id failed within a cooldown (default 30 min); at most one open autofix PR at a time; never act on non-`prod` namespaces.
4. **Fix selection:** read the current `ARG BASE_IMAGE=` from `Dockerfile` on `main` (GitHub contents API). Iterate `simulation/candidates.yaml` newer than current; for each candidate, **run Trivy locally** and accept the first one with **zero fixable HIGH/CRITICAL**. If none qualifies, open a GitHub **issue** labelled `needs-human` and emit `remediation_failed`.
5. **Change set (allow-list):** only the `ARG BASE_IMAGE=` line in `app/Dockerfile` and an appended entry in `docs/security-changelog.md`. Assert by diff that nothing else changed before pushing.
6. **PR:** create branch `autofix/<remediation_id>` from `main` head, commit (`fix(security): bump base image to <new> (CVE-…)`), push via API, open PR with a body containing a CVE table (id, severity, package, installed → fixed), old/new base, Trivy before/after counts, and a note that merge is gated by `jenkins/pipeline`. Label `security-autofix`. Emit `pr_opened`.
7. Unit tests with mocked GitHub and Trivy: detection grouping, idempotency, candidate selection, allow-list enforcement, issue fallback.
8. Compose service `patcher` (command `watch`, poll every 30 s), mounting the `tools-reader` kubeconfig read-only, `simulation/` read-only, and a writable state volume. Needs `trivy` in the tools image.

**Acceptance gate**
- Run `simulate-cve.sh`; within ~2 minutes a PR appears with the correct, minimal diff and well-formed body.
- Jenkins builds the PR branch (webhook), strict scan passes, status `jenkins/pipeline` is reported on the PR.
- Re-running the patcher does not create a second PR (idempotent).
- Unit tests pass.

**Pitfalls:** The PR's CI run needs the webhook to fire for `autofix/*`; confirm the job's branch specifier. GitHub API rate limits; use conditional requests or sensible polling.

---

## P11 — Closed loop (Tier 3): auto-merge, rollout, confirmation

**Objective:** From "CVE detected" to "fixed in production" with no human action, **still passing through the gate**.

**Tasks**
1. Branch protection on `main` (configure via API or document the manual step): require status check `jenkins/pipeline`; the patcher's PAT must not be able to bypass it (do not grant admin bypass to the bot).
2. `wait`: poll commit status for the PR head SHA until `success|failure|error` or timeout (default 20 min). Emit `ci_passed`.
3. **Merge:** if success → squash-merge via API with a standard message → emit `pr_merged`. If failure/timeout → comment on PR, label `needs-human`, emit `remediation_failed`, and stop (no retry storm).
4. **Confirm:** after merge, wait for the `main` pipeline (webhook-triggered) to finish; then watch the app's Deployment image digest change and the new VulnerabilityReport for the new digest. When none of the original CVE IDs remain: emit `rollout_complete` and `cve_resolved` with `remediation.mttr_seconds = now - first cve_detected timestamp`. If CVEs persist after rollout, emit `remediation_failed` with details.
5. Safety: dry-run flag (`--dry-run`) that does everything except merge; a kill switch (`PATCHER_ENABLED=false` in env or a `KILL` file).
6. Run `demo/zero-downtime-check.sh` in parallel with the rollout during the loop.

**Acceptance gate (full closed loop, with no human interaction after the trigger)**
1. `simulate-cve.sh` → `cve_detected`.
2. PR opened → Jenkins green → PR merged automatically.
3. `main` pipeline: scan clean, signed, attested, deployed by digest, **admitted by Kyverno**.
4. New VulnerabilityReport has none of the original CVEs; `cve_resolved` with MTTR recorded.
5. Zero non-200 responses during the rollout.
6. Negative test: make the PR's CI fail (e.g., inject a failing test on the branch in a test run) → patcher does **not** merge, labels `needs-human`.
7. Repeatable via `reset.sh`, twice in a row.

**Pitfalls:** Race between PR merge and the `main` webhook; wait for the build that matches the merge commit SHA, not "latest build". Keep timeouts generous but finite.

---

## P12 — Kibana dashboards

**Objective:** One dashboard that tells the story; saved as code.

**Tasks**
1. Build in Kibana, then export to `elk/kibana/dashboards.ndjson`; `import.sh` imports idempotently (`POST /api/saved_objects/_import?overwrite=true`, header `kbn-xsrf: true`). Wire into `make up`.
2. **Dashboard "zt-gate-heal Overview"** with these panels:
   1. **App activity:** requests per minute by status class; p95 latency (`latency_ms`); top paths.
   2. **Pipeline health:** builds by outcome over time; stage durations; last build SHA.
   3. **Supply-chain gate:** admission denials over time and a table of recent denials (time, rule, image, reason).
   4. **Vulnerability posture:** count of HIGH/CRITICAL by image digest over time (shows rise on simulation, drop after patch).
   5. **Remediation timeline:** ordered event table filtered to `event.dataset: remediation` (`cve_detected → pr_opened → ci_passed → pr_merged → rollout_complete → cve_resolved`).
   6. **MTTR metric:** latest `remediation.mttr_seconds`.
   7. **Replica count** (optional): from Kubernetes events or Metricbeat if time permits.
3. Provide a saved search `Security timeline` sorted ascending by `@timestamp`.

**Acceptance gate**
- Fresh stack + `import.sh` → dashboard renders without manual setup.
- Running Flow 2 and Flow 3 populates panels 3–6 visibly.

---

## P13 — Demo rehearsal, evidence, report

**Tasks**
1. `demo/run-all.sh` runs the full scripted sequence with pauses and on-screen captions (Part D). `make demo` calls it. `make reset` returns to baseline.
2. Rehearse **three times** end to end. Record a screen capture of a fully successful run as a **backup**.
3. Collect evidence in `docs/evidence/` for each phase (screenshots, command output, Jenkins stage view, Kibana, Docker Hub, Kyverno denial text).
4. `docs/architecture.md`: diagram (B1), trust boundaries (B3), flows (B4), tool justifications (B9), threat model (what the gate stops and what it does not: e.g., compromised build host, malicious dependency with no CVE, stolen Vault root token).
5. `docs/report-outline.md` to feed the final report: problem, architecture, implementation per tool, security design, simulation approach and its limits, results (MTTR, zero-downtime numbers, denial evidence), limitations, future work (keyless signing with OIDC, GitOps, SLSA provenance, Vault HA/auto-unseal, multi-cluster).
6. A short `README.md`: quick start (`cp .env.example .env`, `make bootstrap`, `make up`, `make policies`, `make demo`).

**Acceptance gate:** a person other than the author can follow the README on a clean machine and reach the MVP demo.

---

# PART D — DEMO SCRIPT (~8 minutes)

| # | Step | What the audience sees |
|---|---|---|
| 1 | **Normal change.** Edit the banner, push. | Webhook fires; Jenkins stages: test → build → scan → SBOM → push → sign → attest → deploy. Browser refresh shows new banner/SHA. |
| 2 | **Show the supply chain artifacts.** | `cosign verify`, attestation payload, SBOM file; Docker Hub digest matches the running pod's image. |
| 3 | **Attack A/B/C/D/E.** | Each denied by Kyverno with a clear reason. Cluster unchanged. |
| 4 | **Kibana: denials.** | `admission_denied` events and the recent-denials table. |
| 5 | **Simulate a new CVE.** `./simulation/simulate-cve.sh` | `cve_detected` appears; vulnerability panel jumps. |
| 6 | **Watch the loop run.** | PR appears → Jenkins builds PR branch → green → auto-merge → `main` pipeline → rollout. `zero-downtime-check.sh` in a split terminal shows 100 % 200s. |
| 7 | **Resolution.** | `cve_resolved`, MTTR value, vulnerability panel drops. |
| 8 | **Scale.** Optional: run `hpa-load.sh`. | Replicas climb and fall. |

Talking points to include: the patcher's PR passes the *same* gate as a human commit; the pipeline cannot alter the policies; secrets are never in the repo; simulated CVE rationale (B5).

---

# PART E — RISK REGISTER AND FALLBACKS

| Risk | Likelihood | Impact | Mitigation / Fallback |
|---|---|---|---|
| Webhook tunnel unavailable | Med | High | `pollSCM('H/2 * * * *')` temporarily; use a stable tunnel (reserve a subdomain). |
| Cosign ↔ Kyverno version mismatch (bundle/format) | Med | High | Pin a known-compatible pair; test sign+verify with Kyverno in P7/P8 before building on it. |
| Trivy Operator ignore-file/TTL values differ by chart version | Med | Med | Use embargo fallback (B5) or fixture replay. |
| No suitable OLD/NEW base pair on the day | Low-Med | Med | Widen `candidates.yaml` (other Python minor/variant, or Debian vs Alpine variant); run `pick-base-image.sh` well before the demo. Freeze the selection. |
| Docker Hub rate limits | Med | Med | Authenticated pulls; `imagePullSecrets`; cache base images locally. |
| Kyverno denial not surfaced as events | Med | Low | Client-side `admission_denied` events from demo scripts; still show Kyverno's message live. |
| Resource exhaustion on the host | Med | High | Respect B8 limits; stop Kibana during build-heavy steps if necessary; shrink Elasticsearch heap; prune Docker. |
| Auto-merge race / flakiness | Med | Med | Merge only on green status for exact head SHA; backup video; `--dry-run` + manual merge as degraded mode (still shows the loop). |
| Vault dev-mode restart wipes data | Med | Med | Idempotent bootstrap in `make up`; or use file mode. |
| Kyverno `failurePolicy: Fail` blocks cluster when Kyverno is down | Low | Med | Multiple replicas; exclude system namespaces; document. |
| Jenkins can't reach k3s API from container | Med | High | `extra_hosts` + `--tls-san`; test in P2 with `curl -k https://host.docker.internal:6443`. |

**Degradation order if time runs out:** drop P12 extras (replica panel) → drop P11 (keep P10 with manual merge) → drop P10 (show Trivy Operator detection + exporter) → never drop P6–P9.

---

# PART F — DEFINITION OF DONE

**Mandatory workflow (20)**
- [ ] Push to GitHub triggers Jenkins via hook trigger for GITScm polling.
- [ ] Jenkins fetches, builds, runs automated tests (failure stops the pipeline).
- [ ] Image pushed to Docker Hub by digest.
- [ ] Image deployed to k3s; browser refresh shows the change.
- [ ] App logs flow to ELK; Kibana dashboard shows activity.

**Advanced (3)**
- [ ] Vault stores all secrets; AppRole with least-privilege policies.
- [ ] Ansible roles (≥ 8) used for provisioning and deployment.
- [ ] HPA demonstrably scales the app.

**Domain: DevSecOps (5)**
- [ ] Trivy scan gate, Syft SBOM, Cosign signature + attestation in every `main` build.
- [ ] Kyverno enforces signature, attestation and registry rules; five attack demos denied.
- [ ] Trivy Operator rescans runtime workloads.

**Innovation (2)**
- [ ] Simulated-CVE → PR → CI → auto-merge → signed rollout → `cve_resolved` with MTTR, no human action.
- [ ] Failure path proven: failing CI prevents merge.
- [ ] Zero-downtime rollout measured.

**Hygiene**
- [ ] No secrets in Git history (`gitleaks` clean).
- [ ] `VERSIONS.md`, `PROGRESS.md`, `docs/decisions.md`, `docs/architecture.md`, `README.md` complete.
- [ ] Clean-machine reproduction works; backup demo video recorded.

---

# APPENDICES (reference snippets — adapt and **VERIFY** against pinned versions)

## Appendix A — Jenkinsfile skeleton

```groovy
pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'MINUTES')
  }
  environment {
    IMAGE_REPO = "docker.io/${env.DH_USER}/zt-app"
    LOGSTASH_URL = 'http://logstash:8085'
  }
  stages {
    stage('Init') {
      steps {
        script {
          env.SHORT_SHA = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
          env.FULL_SHA  = sh(returnStdout: true, script: 'git rev-parse HEAD').trim()
          env.IS_MAIN   = (env.GIT_BRANCH ==~ /(origin\/)?main/) ? 'true' : 'false'
          env.IS_AUTOFIX = (env.GIT_BRANCH ==~ /(origin\/)?autofix\/.*/) ? 'true' : 'false'
        }
        sh './scripts/ci/emit-event.sh pipeline stage_start Init'
        sh './scripts/ci/gh-status.sh pending'
      }
    }
    stage('Secrets') {
      steps {
        withCredentials([string(credentialsId: 'vault-role-id',  variable: 'ROLE_ID'),
                         string(credentialsId: 'vault-secret-id', variable: 'SECRET_ID')]) {
          // single-quoted so Groovy never interpolates secrets
          sh '''
            set -eu
            umask 077; mkdir -p "$WORKSPACE@tmp/sec"
            export VAULT_TOKEN=$(vault write -field=token auth/approle/login role_id="$ROLE_ID" secret_id="$SECRET_ID")
            vault kv get -field=username secret/zt/dockerhub > "$WORKSPACE@tmp/sec/dh_user"
            vault kv get -field=token    secret/zt/dockerhub > "$WORKSPACE@tmp/sec/dh_token"
            vault kv get -field=private_key secret/zt/cosign > "$WORKSPACE@tmp/sec/cosign.key"
            vault kv get -field=password    secret/zt/cosign > "$WORKSPACE@tmp/sec/cosign.pass"
            vault kv get -field=token secret/zt/github-jenkins > "$WORKSPACE@tmp/sec/gh_token"
          '''
        }
      }
    }
    stage('Unit tests') {
      steps {
        sh 'cd app && pip install -q -r requirements-dev.txt && pytest --junitxml=../junit.xml'
      }
      post { always { junit 'junit.xml' } }
    }
    stage('Build') {
      steps {
        sh 'docker build -t "$IMAGE_REPO:$SHORT_SHA" --build-arg GIT_SHA="$SHORT_SHA" app/'
      }
    }
    stage('Scan + SBOM') {
      steps {
        sh '''
          trivy image --ignore-unfixed --severity HIGH,CRITICAL --format json -o trivy.json "$IMAGE_REPO:$SHORT_SHA"
          # gate: fixable CRITICAL fails the build; autofix branches must have zero fixable HIGH+CRITICAL
          if [ "$IS_AUTOFIX" = "true" ]; then SEV=HIGH,CRITICAL; else SEV=CRITICAL; fi
          trivy image --ignore-unfixed --severity "$SEV" --exit-code 1 "$IMAGE_REPO:$SHORT_SHA"
          jq '{scanner:"trivy",
               critical:([.Results[]?.Vulnerabilities[]? | select(.Severity=="CRITICAL")] | length),
               high:([.Results[]?.Vulnerabilities[]? | select(.Severity=="HIGH")] | length),
               image:env.IMAGE_REPO, gitSha:env.SHORT_SHA, time:(now|todate)}' trivy.json > scan-summary.json
          syft "$IMAGE_REPO:$SHORT_SHA" -o spdx-json=sbom.spdx.json
        '''
        archiveArtifacts artifacts: 'trivy.json,scan-summary.json,sbom.spdx.json'
      }
    }
    stage('Push + Sign + Attest') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps {
        sh '''
          set -eu
          S="$WORKSPACE@tmp/sec"
          docker login -u "$(cat $S/dh_user)" --password-stdin < $S/dh_token
          docker push "$IMAGE_REPO:$SHORT_SHA"
          DIGEST=$(docker inspect --format '{{index .RepoDigests 0}}' "$IMAGE_REPO:$SHORT_SHA")   # repo@sha256:...
          echo "$DIGEST" > image_ref.txt
          export COSIGN_PASSWORD="$(cat $S/cosign.pass)"
          cosign sign   --key $S/cosign.key --yes "$DIGEST"
          cosign attest --key $S/cosign.key --yes --type https://zt-gate.local/scan-summary/v1 --predicate scan-summary.json "$DIGEST"
          cosign attest --key $S/cosign.key --yes --type spdxjson --predicate sbom.spdx.json "$DIGEST"
          cosign verify --key security/cosign.pub "$DIGEST" >/dev/null
        '''
        // VERIFY cosign flags for your pinned version (e.g. tlog upload settings)
      }
    }
    stage('Deploy') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps {
        sh '''
          cd ansible
          ansible-playbook playbooks/deploy.yml -e image_ref="$(cat ../image_ref.txt)" -e git_sha="$SHORT_SHA"
        '''
      }
    }
    stage('Smoke test') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps { sh './scripts/ci/smoke.sh "$SHORT_SHA" 120' }
    }
  }
  post {
    success { sh './scripts/ci/gh-status.sh success; ./scripts/ci/emit-event.sh pipeline build_result success' }
    failure { sh './scripts/ci/gh-status.sh failure; ./scripts/ci/emit-event.sh pipeline build_result failure' }
    always  { sh 'rm -rf "$WORKSPACE@tmp/sec" || true'; cleanWs() }
  }
}
```

Notes: add `scripts/ci/{emit-event,gh-status,smoke}.sh`. The Docker Hub login uses `--password-stdin` correctly (fix the one-liner if your shell complains). On non-`main` branches the pipeline stops after scan (no push).

## Appendix B — Kyverno policies

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: verify-signature-and-scan
spec:
  validationFailureAction: Audit        # switch to Enforce after the Audit run is clean
  failurePolicy: Fail
  webhookTimeoutSeconds: 30
  background: false
  rules:
    - name: verify-signature
      match:
        any:
          - resources:
              kinds: ["Pod"]
              namespaceSelector:
                matchLabels:
                  zt-gate: enforced
      verifyImages:
        - imageReferences:
            - "docker.io/<DH_USER>/zt-app*"
          mutateDigest: true
          verifyDigest: true
          required: true
          attestors:
            - entries:
                - keys:
                    publicKeys: |-
                      -----BEGIN PUBLIC KEY-----
                      <contents of security/cosign.pub>
                      -----END PUBLIC KEY-----
                    rekor:
                      ignoreTlog: true      # VERIFY: matches how Jenkins signs (tlog disabled)
                    ctlog:
                      ignoreSCT: true
          attestations:
            - type: https://zt-gate.local/scan-summary/v1
              attestors:
                - entries:
                    - keys:
                        publicKeys: |-
                          -----BEGIN PUBLIC KEY-----
                          <same key>
                          -----END PUBLIC KEY-----
                        rekor: { ignoreTlog: true }
                        ctlog: { ignoreSCT: true }
              conditions:
                - all:
                    - key: "{{ critical }}"
                      operator: Equals
                      value: 0
---
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: restrict-image-source
spec:
  validationFailureAction: Audit
  background: true
  rules:
    - name: only-our-repo
      match:
        any:
          - resources:
              kinds: ["Pod"]
              namespaceSelector:
                matchLabels:
                  zt-gate: enforced
      validate:
        message: "Images in prod must come from docker.io/<DH_USER>/zt-app."
        pattern:
          spec:
            containers:
              - image: "docker.io/<DH_USER>/zt-app*"
```

Remember: also cover `initContainers` and `ephemeralContainers` if used; **VERIFY** attestation field paths (`{{ critical }}` refers to fields of the predicate) and the `rekor`/`ctlog` option names in your Kyverno version.

## Appendix C — Logstash pipeline sketch

```conf
input {
  beats { port => 5044 }
  http  { port => 8085 codec => json }
}
filter {
  if [kubernetes][namespace] == "prod" {
    json { source => "message" skip_on_invalid_json => true }
    mutate { add_field => { "[@metadata][dataset]" => "app" } }
  } else if [event][dataset] {
    mutate { add_field => { "[@metadata][dataset]" => "%{[event][dataset]}" } }
  } else {
    mutate { add_field => { "[@metadata][dataset]" => "other" } }
  }
}
output {
  elasticsearch {
    hosts => ["http://elasticsearch:9200"]
    index => "spe-%{[@metadata][dataset]}-%{+YYYY.MM.dd}"
  }
}
```

## Appendix D — Vault policies

```hcl
# policies/jenkins.hcl
path "secret/data/zt/dockerhub"      { capabilities = ["read"] }
path "secret/data/zt/github-jenkins" { capabilities = ["read"] }
path "secret/data/zt/cosign"         { capabilities = ["read"] }

# policies/patcher.hcl
path "secret/data/zt/github-patcher" { capabilities = ["read"] }
```

AppRole settings: `token_ttl=15m`, `token_max_ttl=30m`, `secret_id_ttl` as short as practical, `token_policies=<role>`.

## Appendix E — Patcher design

```
ztools patcher watch|once|simulate [--dry-run] [--report FILE]

main loop (every 30 s):
  if killswitch(): return
  findings = detect.read_reports(kube, ns="prod", min_sev="HIGH", fixable=True, exclude=embargo)
  if not findings: return
  rid = remediation_id(findings, current_base_image())
  state.first_seen.setdefault(rid, now())        # for MTTR
  if github.open_pr_or_branch(rid) or state.in_cooldown(rid) or github.any_open_autofix(): return
  new_base = fix.select_base(current_base, candidates, trivy_verify)   # first with 0 fixable HIGH+CRIT
  if not new_base: github.open_issue(...); events.emit("remediation_failed"); return
  diff = fix.apply(dockerfile, new_base) + fix.changelog(findings)
  assert allowed_paths(diff) == {"app/Dockerfile", "docs/security-changelog.md"}
  pr = github.create_branch_commit_pr(rid, diff, body=render_body(findings, new_base))
  events.emit("pr_opened", pr=pr)
  if dry_run: return
  status = wait.for_status(pr.head_sha, context="jenkins/pipeline", timeout=20*60)
  if status == "success":
      events.emit("ci_passed"); github.squash_merge(pr); events.emit("pr_merged")
      wait.for_rollout(deployment="zt-app", expect_new_digest=True)
      wait.until_cves_absent(findings)
      events.emit("rollout_complete"); events.emit("cve_resolved", mttr=now()-state.first_seen[rid])
  else:
      github.comment_and_label(pr, "needs-human"); events.emit("remediation_failed")
```

Module split: `detect`, `fix`, `github`, `wait`, `state`, `vault`, `events`; each unit-tested with mocks. Log JSON to stdout and POST events to Logstash.

## Appendix F — HPA / Deployment essentials

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata: { name: zt-app, namespace: prod }
spec:
  scaleTargetRef: { apiVersion: apps/v1, kind: Deployment, name: zt-app }
  minReplicas: 2
  maxReplicas: 6
  metrics:
    - type: Resource
      resource:
        name: cpu
        target: { type: Utilization, averageUtilization: 50 }
```

Deployment must define: `strategy.rollingUpdate {maxUnavailable: 0, maxSurge: 1}`, `readinessProbe`, `livenessProbe`, `resources.requests/limits`, `securityContext` (`runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `seccompProfile: RuntimeDefault`), writable `emptyDir` for `/tmp` if needed.

## Appendix G — JCasC sketch

```yaml
jenkins:
  systemMessage: "zt-gate-heal CI"
  securityRealm:
    local:
      allowsSignup: false
      users:
        - id: admin
          password: "${JENKINS_ADMIN_PASSWORD}"
  authorizationStrategy:
    loggedInUsersCanDoAnything: { allowAnonymousRead: false }
  globalNodeProperties:
    - envVars:
        env:
          - { key: DH_USER,    value: "${DOCKERHUB_USER}" }
          - { key: VAULT_ADDR, value: "http://vault:8200" }
credentials:
  system:
    domainCredentials:
      - credentials:
          - string: { scope: GLOBAL, id: vault-role-id,   secret: "${VAULT_JENKINS_ROLE_ID}" }
          - string: { scope: GLOBAL, id: vault-secret-id, secret: "${VAULT_JENKINS_SECRET_ID}" }
jobs:
  - script: >
      pipelineJob('zt-gate-heal') {
        definition {
          cpsScm {
            scm {
              git {
                remote { url('https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}.git') }
                branches('*/main', '*/autofix/*')
              }
            }
            scriptPath('Jenkinsfile')
          }
        }
        triggers { githubPush() }     // "GitHub hook trigger for GITScm polling"
      }
```

Inject the `${...}` values via container environment (from `.env` and `.secrets/`), never inline. If the repo is private, add a git credential (from Vault or env).

---

**End of handout.** Start with Part A, create `PROGRESS.md`, and begin P0. Report after every phase using the format in A5.