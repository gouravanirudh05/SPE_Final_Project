# Report outline

## 1. Problem
Teams ship images nobody can verify, and CVEs appear after deployment. Claim: *autonomous remediation
that cannot bypass the security gate*. Bound it: the admission gate is enforced by Kubernetes; the
green-CI rule is enforced by the patcher, not by GitHub.

## 2. Architecture
Diagram, trust boundaries, flows, threat model: `docs/architecture.md`.

## 3. Implementation per tool
Git/GitHub webhook, Jenkins (JCasC), Docker and Compose, Ansible roles, k3s and HPA, ELK, Vault, Trivy,
Syft, Cosign, Kyverno, Trivy Operator, `ztools`. Observability (sources, datasets, dashboard): `docs/elk.md`. Pinned versions: `VERSIONS.md`. Why: `docs/decisions.md`.

## 4. Security design
- Scan before push; sign by digest; attest the real scan counts; verify before deploy and at admission.
- Attack D is the key result: a valid signature from the real key is still refused.
- Patcher allow-list: Dockerfile line 1 and an append-only changelog.

## 5. Simulation and its limits
The CVEs are real; only their *publication time* is simulated (ignore list lifted on demand). So MTTR
starts at detection, excludes vulnerability-database lag, and uses a fix already known to exist.

## 6. Results (evidence paths)
| Result | Value | Evidence |
|---|---|---|
| Rollout under polling (P3) | 560/560 HTTP 200 | `p3/02-zero-downtime.txt` |
| HPA | 2 to 6 replicas | `p3/04-hpa-load.txt` |
| Attacks A to E | all denied, cluster unchanged | `p8/attack-*.txt` |
| CRITICAL base in CI | 13 CRITICAL, not pushed | `p7/gate-critical-base.txt` |
| Closed loop, runs 1, 3, 4 | MTTR 258, 243, 237 s; 7537 requests, 0 non-200 | `p11/02-*`, `p11/07-*` |
| Closed loop, run 2 | failed on a network reset; bug found and fixed | `p11/05-run2-loop.txt` |
| PR with failing CI | not merged, `needs-human` | `p11/08-failing-ci.txt` |
| Full rehearsals | see files | `p13/rehearsal-*.txt` |

MTTR is three runs on one laptop: report the values, not a distribution.

## 7. Incidents worth discussing
Docker packages removed by a faulty Ansible role (P2); Trivy Operator severity bug #3022 (P9); in-flight
merge lost on a network reset (P11). All in `docs/decisions.md`.

## 8. Limitations
No branch protection; bot token belongs to the repo admin; Vault dev mode with a host-side key seed; no
transparency log; Docker socket in Jenkins; Elasticsearch unauthenticated; single node; base-image fixes
only.

## 9. Future work
Separate bot account and protected `main`; keyless signing; GitOps; SLSA provenance; Vault HA and
auto-unseal; Kyverno CEL policies; dependency bumps; multi-cluster.
