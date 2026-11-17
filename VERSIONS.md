# Pinned versions

Every image, chart, CLI, plugin, and collection is pinned. `latest` is never used. Versions were selected on 2026-11-16, preferring releases that were at least two weeks old.

## Host / cluster

| Tool | Pinned version | Where used |
|---|---|---|
| k3s | `v1.35.10+k3s1` | `ansible/roles/k3s` (matches host kubectl 1.35) |
| Helm (host) | `v3.20.0` | host, pre-installed |
| kubectl (host) | `v1.35.0` | host, pre-installed |
| Ansible core (host) | `2.21.5` | host, pre-installed |

## Supply-chain CLIs (installed into `.tools/bin` by `scripts/install-tools.sh`, and into the Jenkins image)

| Tool | Pinned version | Where used |
|---|---|---|
| Trivy | `v0.76.1` | Jenkins scan stage, `simulation/pick-base-image.sh`, tools image |
| Syft | `v1.56.0` | Jenkins SBOM stage |
| Cosign | `v3.1.2` (= Kyverno v1.19.2's sigstore/cosign/v3 dependency) | Jenkins sign/attest, demo attack scripts |
| Kyverno CLI | `v1.19.2` | `kyverno test k8s/tests/` |
| Vault CLI | `2.2.1` | Jenkins, bootstrap |
| gitleaks | `v8.30.1` | `make lint` |

## Lint / test (Python, installed into `.venv-tools` via uv)

| Tool | Pinned version |
|---|---|
| ruff | `0.17.3` |
| yamllint | `1.38.0` |
| ansible-lint | `26.10.1` |
| shellcheck-py (shellcheck) | `0.11.0.1` |
| pytest | `9.1.1` |

## Application (`app/`)

| Component | Pinned version |
|---|---|
| Base image | `python:3.12.15-slim-bookworm@sha256:57d96f…` (OLD, P9) → patcher bumps to `python:3.12.16-slim-bookworm@sha256:0f0861…` (NEW) |
| Flask | `3.1.3` |
| gunicorn | `26.2.0` |

## Compose services

| Service | Image | Notes |
|---|---|---|
| Jenkins | `jenkins/jenkins:2.580.2-lts-jdk21` (+ docker CLI 29.9.2, buildx 0.38.1, kubectl v1.35.0, vault 2.2.1, ansible-core 2.21.6; plugins in `compose/jenkins/plugins.txt`) | P6 |
| ngrok | `ngrok/ngrok:3.39.13-debian` | P6 webhook tunnel |
| Vault | `hashicorp/vault:2.2.1` | P5 |
| Elasticsearch / Logstash / Kibana | `8.19.23` (docker.io/library) | P4 |

## Kubernetes add-ons (Helm)

| Chart | Chart version | App version |
|---|---|---|
| `kyverno/kyverno` | `3.9.2` | `v1.19.2` |
| `aqua/trivy-operator` | `0.33.2` | `0.31.2` (bundles trivy 0.71.1; 0.32+ has severity bug #3022) |
| Filebeat (DaemonSet manifest) | `docker.io/elastic/filebeat:8.19.23` | P4 |

## ztools image

| Component | Pinned |
|---|---|
| Base | `python:3.12.16-slim-bookworm@sha256:0f086103…` |
| Trivy | `0.76.1` |
| kubernetes / requests / hvac / pyyaml | `37.0.1` / `2.34.2` / `2.4.0` / `6.0.3` |
