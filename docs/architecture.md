# Architecture

## System overview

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

## Trust boundaries (as built)

1. **The pipeline cannot change the gate.** `jenkins-deployer` is limited to `prod`; policies are applied only with the admin kubeconfig (`make policies`). Evidence: `docs/evidence/p8/03-*`.
2. **The patcher merges only on green CI, enforced by its own code.** It waits for `jenkins/pipeline` on the exact head SHA and pins the merge to that SHA. GitHub does **not** enforce this: branch protection is unavailable on this private repo. Its Kubernetes identity is read-only.
3. **Secrets come from Vault at runtime** by AppRole, one least-privilege policy per consumer. The seeds (`.env`, `.secrets/`) are on the host, git-ignored.
4. **Only images signed with our key and attested `critical == 0` start in `prod`**, however they arrived.
5. **System and security namespaces are outside the gate**, so a Kyverno outage blocks new `prod` pods only.

## Flows

**Commit:** push → webhook → test → build → Trivy gate → SBOM → push → sign and attest → verify → deploy by digest → Kyverno → smoke test.

**Attack demos:** unsigned, wrong key, tampered tag, real key with CRITICAL attestation, foreign registry. All are denied with the cluster unchanged (`docs/evidence/p8/`).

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

## Tool choices

| Choice | Why | Trade-off acknowledged |
|---|---|---|
| Kyverno over OPA Gatekeeper | Native `verifyImages` + attestation conditions in YAML; no Rego needed for signature checks. | Less expressive than Rego for exotic policy. |
| Key-based Cosign over keyless | Keyless needs a trusted OIDC issuer (GitHub Actions etc.); local Jenkins has none. Key-based lets Vault custody the key, strengthening the secrets story. | Key management burden; no transparency-log identity binding (Rekor upload disabled for the local setup, **VERIFY**). |
| k3s over minikube | Lower footprint, bundled metrics-server, simple install via Ansible. | Fewer addons out of the box. |
| Custom patcher over Renovate | Trigger is a runtime Trivy Operator report, which Renovate cannot consume. | More code to maintain. |
| Jenkins + Ansible deploy over Argo CD/Flux | Matches course toolset; fewer components. | Not pull-based GitOps. |
| Vault dev vs file mode | Dev mode is simplest; file storage mode with manual unseal is more realistic. | Dev mode loses data on restart; document it. |
| Docker socket mounted into Jenkins | Simplest image builds. | Privileged; acceptable for a local lab, stated as a risk. |

Beyond the original plan: Trivy Operator is held at 0.31.2 because later releases report some HIGH findings as UNKNOWN (upstream #3022).

## Threat model

| Threat | Outcome |
|---|---|
| Unsigned, tampered or foreign image | Blocked at admission |
| Image with known fixable CRITICAL CVEs | Blocked in CI, and at admission by the attestation |
| CVE published after deploy | Detected at runtime; patched if a clean base exists, otherwise an issue for a human |
| Compromised Jenkins or build host | **Not stopped.** It can sign anything: it holds the key at build time and the Docker socket |
| Stolen patcher token | **Not stopped by GitHub.** It can push to `main`, which Jenkins then builds and signs |
| Stolen Vault root token or host access | **Not stopped.** Includes the Cosign key seed |
| Malicious dependency with no CVE | **Not stopped** |
| Vulnerable Python dependency | Detected, **not auto-fixed**: the patcher only bumps the base image |
| Signature replay | No transparency log, so there is no public record of signatures |
