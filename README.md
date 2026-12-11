# zt-gate-heal

Zero-trust supply chain gate with a self-healing vulnerability patcher (CSE 816 SPE project, DevSecOps).
Every image is tested, scanned, given an SBOM, signed and attested. Kyverno refuses anything else in
`prod`. When Trivy Operator finds a fixable HIGH/CRITICAL CVE in a running pod, a bot opens a base-image
PR, merges it only on green CI, and confirms the rollout.

## Quick start (Ubuntu, 16 GB RAM recommended, sudo for `bootstrap`)

```bash
cp .env.example .env          # fill in every empty value; needs a public Docker Hub repo `zt-app`
make tools && make doctor     # pinned CLIs, no root
make bootstrap ARGS="-K"      # host, k3s, compose stack, Vault, Jenkins, Kyverno, Trivy Operator
scripts/github-setup.sh       # GitHub webhook, using your `gh` login
```

Building for another account? Vault bootstrap creates your own Cosign key and rewrites
`security/cosign.pub`. Then run `scripts/render-policies.sh`, commit, and deploy once through Jenkins
before enforcing:

```bash
make policies ARGS="-e kyverno_mode=Audit"   # check policy reports are clean, then
make policies                                # Enforce
make reset && simulation/automerge.sh on
make demo                                    # PAUSE=0 make demo runs unattended
```

After a reboot: `sudo systemctl start docker k3s && make up`.

| UI | URL |
|---|---|
| App | http://localhost:30080 |
| Jenkins | http://localhost:8080 |
| Kibana (dashboard "zt-gate-heal Overview") | http://localhost:5601 |

What lands in ELK (app logs, pipeline stages, admission denials, CVEs, the remediation timeline,
Vault secret access, the bots' own logs) and how to query it: [docs/elk.md](docs/elk.md).

`make test` and `make lint` run offline. Design: [docs/architecture.md](docs/architecture.md).
Decisions and incidents: [docs/decisions.md](docs/decisions.md). Status: [PROGRESS.md](PROGRESS.md).

## Known limits

`main` has no GitHub branch protection (private repo without Pro); the green-CI rule is enforced by the
patcher itself. Vault runs in dev mode, Elasticsearch has no authentication, and Jenkins mounts the
Docker socket. These are lab trade-offs, listed in the threat model.
