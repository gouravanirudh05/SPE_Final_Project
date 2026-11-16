# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project state

This repo is **pre-implementation**. Today it holds only `README.md`, `problem.md` (the original project brief) and `Handout.md`. `Handout.md` is the authoritative spec and operating manual for building **`zt-gate-heal`**: a Zero-Trust Supply Chain Gate with a Self-Healing Vulnerability Patcher. It is the CSE 816 Software Production Engineering final project (DevSecOps domain, 30-mark rubric in Handout §A1).

Before doing any work, read `Handout.md` Part A (operating rules) and Part B (architecture). Then work through Part C phases **P0 → P13 strictly in order**. Each phase ends with an acceptance gate that must pass before the next phase starts. Check `PROGRESS.md` (once it exists) to find the current phase.

## Non-negotiable rules (Handout §A2)

- **Never weaken a security control to get green.** Don't disable Kyverno, loosen a policy, skip a scan or add blanket ignores. Fix the cause, or document the blocker.
- **No secrets in Git, logs, images or output.** Secrets come from Vault at runtime or a git-ignored `.env`. In the Jenkinsfile, use single-quoted `sh` with env vars; Groovy interpolation leaks secrets.
- **Pin every version** (images, Helm charts, CLIs, Jenkins plugins, Ansible collections) and record it in `VERSIONS.md`. Never use `latest`.
- **Idempotent:** every Ansible role and script must be safely re-runnable. A second `make bootstrap` should report `changed=0`.
- **Commits:** use `feat(pN): …`, `fix(pN): …` or `docs(pN): …`, one per meaningful step. Tag `phase-N-done` when a phase is complete.
- **Evidence:** put acceptance-gate output in `docs/evidence/pN/`. Update `PROGRESS.md` (phase/status/date/commit/notes/fallback) and append rationale to `docs/decisions.md` after every phase. Report to the human in the exact `PHASE Pn — … — DONE|BLOCKED` format in §A5.
- **Ask the human only for the §A3 inputs** (the `.env` values: GitHub PATs, Docker Hub creds, webhook URL, `HOST_IP`, `VAULT_UNSEAL_MODE`). Everything else is either decided in §A4 or yours to decide and log.
- **Time-box:** after 3 distinct failed attempts, record the failure in `PROGRESS.md`, apply the Part E fallback and move on.
- **VERIFY markers:** text marked "VERIFY" in the handout means field names or flags may differ for the pinned version (Cosign↔Kyverno compatibility, Trivy Operator `ignoreFile`/report-TTL values, Cosign tlog flag). Check the docs or run an experiment rather than trusting the snippet.

## Fixed decisions (do not re-litigate; Handout §A4)

- k3s single node. Docker Compose on the host runs Jenkins, Vault, Elasticsearch/Logstash/Kibana and `tools` (exporter + patcher). k8s runs the app (ns `prod`), Kyverno, Trivy Operator (`trivy-system`) and Filebeat.
- **Key-based Cosign** (not keyless). The private key and password live in Vault at `secret/zt/cosign`; the public key is committed at `security/cosign.pub`.
- Deploy = Jenkins runs `ansible-playbook deploy.yml -e image_ref=<repo>@<digest>` (role `app_deploy`, `kubernetes.core.k8s`). No Argo CD/Flux. **Always deploy by digest.**
- Python 3.12 / Flask for the app and tools. Declarative Jenkinsfile.
- Thresholds: the gate (build-time and admission) blocks **CRITICAL**. `autofix/*` branches use strict mode (zero fixable HIGH+CRITICAL). The patcher reacts to **HIGH+** at runtime.

## Architecture (big picture)

Three loops share one pipeline and one gate:

1. **Gate (prevent):** push to `main` → webhook → Jenkins: tests → build → Trivy scan (fail on fixable CRITICAL) → Syft SBOM → push → Cosign sign + attest (scan summary predicate `https://zt-gate.local/scan-summary/v1`, plus SPDX SBOM) → pre-flight `cosign verify` → Ansible deploy → smoke test (`/version` == SHA). Kyverno admits a pod into namespaces labelled `zt-gate=enforced` only if the signature verifies against `cosign.pub`, the attestation has `critical == 0`, and the image is from `docker.io/$DOCKERHUB_USER/zt-app*`.
2. **Healer (remediate):** Trivy Operator rescans running pods. The `ztools patcher` reads VulnerabilityReports, picks the first newer base image from `simulation/candidates.yaml` that scans clean, and opens PR `autofix/<remediation_id>`. That PR goes through the **same** Jenkins pipeline. The patcher merges only after `jenkins/pipeline` is green for the exact head SHA, then confirms rollout and emits `cve_resolved` with MTTR.
3. **Observe:** every component POSTs ECS-like JSON events (schema in §B6) to Logstash HTTP `:8085`, and Filebeat ships pod logs to `:5044`. Logstash routes on `event.dataset` into the `spe-{app,pipeline,security,remediation}-*` indices. The Kibana data view is `spe-*`.

Trust boundaries that the code must preserve (§B3):
- The `jenkins-deployer` kubeconfig is scoped to ns `prod`. It cannot touch Kyverno policies or cluster-scoped resources. Policies are applied only via `make policies` with the admin kubeconfig.
- The patcher has a read-only k8s credential (`tools-reader`) and cannot bypass the required status check.
- Kyverno, system namespaces and security namespaces are excluded from the gate to avoid deadlock.

Simulated CVE (§B5): the "new CVE" is produced by removing the OLD base image's HIGH CVE IDs (`simulation/baseline-ignore.txt`) from Trivy Operator's ignore list and deleting the VulnerabilityReports. Fallbacks are `simulation/embargo.txt` (patcher-side) and fixture replay. **Never hardcode base-image tags from memory.** Compute them with `simulation/pick-base-image.sh`.

Key coupling points:
- **Line 1 of `app/Dockerfile`** must stay a single `ARG BASE_IMAGE=<tag>` line, because the patcher edits exactly that line. The patcher's change set is allow-listed to this line plus `docs/security-changelog.md`.
- Jenkins branch behaviour: `main` gets the full pipeline. Other branches get test + build only, with no push or deploy. `autofix/*` gets strict scanning.
- The `remediation_id` is `"autofix-" + sha1(sorted CVE IDs + current base image)[:10]`. It is used for patcher idempotency (one open autofix PR at a time, plus a cooldown).

Target layout is in §B7. The main pieces are `app/`, `ansible/roles/*`, `compose/`, `k8s/kyverno-policies/`, `simulation/`, `tools/ztools/` (Python package with `exporter` and `patcher/{detect,fix,github,wait,state}`), `demo/` and `elk/kibana/`. Ports and the RAM budget are in §B8. The app is on NodePort **30080**.

## Commands (planned; created in P0 onward)

The Makefile targets are `doctor`, `up`, `down`, `bootstrap`, `policies`, `deploy`, `demo`, `reset`, `test`, `lint`. Check that a target actually exists in the Makefile before relying on it.

```bash
make doctor                     # verify required tools exist and Docker is running
make lint                       # ansible-lint, yamllint, shellcheck, ruff, gitleaks/detect-secrets
make bootstrap                  # ansible-playbook playbooks/site.yml (use -t <role> for one role)
make up / make down             # compose stack (Jenkins, Vault, ELK, tools); `up` re-seeds Vault
make policies                   # apply Kyverno policies with the admin kubeconfig
make demo / make reset          # demo/run-all.sh / return to baseline

pytest app/tests                               # app tests
pytest app/tests/test_app.py::test_name        # single test
pytest tools/tests                             # ztools tests (mocked GitHub/Trivy)
kyverno test k8s/tests/                        # offline policy tests
docker build -t zt-app:dev --build-arg GIT_SHA=$(git rev-parse --short HEAD) app/
ansible-playbook ansible/playbooks/deploy.yml -e image_ref=docker.io/<user>/zt-app@sha256:...
kubectl --kubeconfig ~/.kube/zt-admin.yaml ...  # admin; scoped kubeconfigs live in .secrets/
```

The `.secrets/`, `.env`, `*.key` and `kubeconfig*` paths are git-ignored and must never be committed.
