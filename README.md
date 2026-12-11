# zt-gate-heal

DevSecOps project for CSE 816 (Software Production Engineering).

Every commit is built into a container image that is scanned with Trivy, gets an SBOM from Syft and is
signed and attested with Cosign. Kyverno only lets signed images with a clean scan run in the cluster.
When a new vulnerability shows up in a running image, a bot opens a pull request that bumps the base
image. The PR goes through the same pipeline, is merged once CI passes, and the fix rolls out with no
downtime. Everything is logged to the ELK stack.

## How it works

1. **Pipeline (Jenkins):** a push to `main` triggers tests → build → Trivy scan (fails on fixable
   CRITICAL) → SBOM → push to Docker Hub → Cosign sign + attest → verify → Ansible deploy by digest →
   smoke test.
2. **Admission gate (Kyverno):** a pod in `prod` is admitted only if its image is signed with our key,
   its scan attestation reports 0 CRITICAL, and it comes from our Docker Hub repo.
3. **Self-healing:** Trivy Operator rescans running pods. The patcher (`tools/`) reads the reports, picks
   a newer base image that scans clean, and opens an `autofix/*` PR. The PR is built with a stricter scan
   (no fixable HIGH either). When it is green the patcher merges it and checks that the vulnerabilities
   are gone.
4. **Secrets (Vault):** Docker Hub, GitHub and Cosign credentials live in Vault. Jenkins and the patcher
   each log in with their own AppRole and can only read their own secrets.
5. **Observability (ELK):** app logs (Filebeat), pipeline events, admission denials, CVE findings, the
   remediation timeline, Vault secret access and the tools' own logs all go to Elasticsearch. Kibana has
   one dashboard, "zt-gate-heal Overview".

| Component | Version | Runs in |
|---|---|---|
| k3s | v1.35.10+k3s1 | host |
| Jenkins | 2.580.2 LTS | Docker Compose |
| Elasticsearch, Logstash, Kibana, Filebeat | 8.19.23 | Compose (Filebeat in k3s) |
| Vault | 2.2.1 (dev mode) | Compose |
| Kyverno | 1.19.2 (chart 3.9.2) | k3s |
| Trivy Operator | 0.31.2 (chart 0.33.2) | k3s |
| Trivy / Syft / Cosign | 0.76.1 / 1.56.0 / 3.1.2 | Jenkins |

All images, charts and tools are pinned in the code (`ansible/inventory/group_vars/all.yml`,
`compose/`, `scripts/install-tools.sh`).

## Requirements

Ubuntu with Docker, Ansible, kubectl, Helm, `gh` (logged in), sudo for the first setup, and about 16 GB
of RAM. You also need a GitHub repo, two fine-grained GitHub tokens (one for Jenkins, one for the
patcher), a public Docker Hub repo called `zt-app` with an access token, and an ngrok account with a
static domain for the GitHub webhook.

## Setup

```bash
cp .env.example .env              # fill in the empty values
make tools && make doctor         # pinned CLIs, no root needed
make bootstrap ARGS="-K"          # k3s, ELK, Vault, Jenkins, Kyverno, Trivy Operator
scripts/github-setup.sh           # adds the GitHub webhook
scripts/render-policies.sh        # Kyverno policies for your Cosign key; commit the result
make policies ARGS="-e kyverno_mode=Audit"   # deploy once through Jenkins, then:
make policies                                # enforce
```

After a reboot:

```bash
sudo systemctl start docker k3s && make up
```

| UI | URL |
|---|---|
| App | http://localhost:30080 |
| Jenkins (user `admin`, password in `.env`) | http://localhost:8080 |
| Kibana | http://localhost:5601 |

## Demo

```bash
simulation/pick-base-image.sh     # refresh the base images against today's CVE data
make reset                        # old base image deployed, vulnerabilities hidden
simulation/automerge.sh on        # let the bot merge its own PR
make demo                         # step by step; PAUSE=0 make demo runs everything
```

The demo pushes a change through the pipeline, then runs five attacks that Kyverno must deny (unsigned
image, wrong key, tampered tag, image with CRITICAL CVEs signed with the real key, foreign image). Next
it "publishes" the vulnerabilities, and the bot fixes them while a checker sends requests every 100 ms
to prove there is no downtime. It ends with an autoscaling test (2 → 6 pods).

The vulnerabilities are real Trivy findings. Only the moment they become visible is simulated: they are
on Trivy Operator's ignore list until `simulation/simulate-cve.sh` removes them.

## Tests

```bash
make test    # app and tools unit tests, offline Kyverno policy tests
make lint    # ruff, yamllint, shellcheck, ansible-lint, gitleaks
```

## Layout

```
app/          Flask app, tests, Dockerfile (line 1 is the base image the patcher edits)
ansible/      roles for host, k3s, ELK/Vault/Jenkins, Kyverno, Trivy Operator, app deploy
compose/      Jenkins, Vault, ELK, ngrok, exporter and patcher
k8s/          Kyverno policies and tests, RBAC, Filebeat, Helm values
scripts/      CI steps, Vault seeding, setup helpers
simulation/   base-image selection and CVE simulation
tools/        exporter and patcher (Python)
demo/         demo scripts
elk/          Elasticsearch template, retention policy, Kibana dashboard
docs/         evidence (screenshots, logs) and the bot's security changelog
```

## Limitations

- GitHub does not enforce the CI check on `main` (no branch protection on this private repo); the
  patcher enforces it itself.
- Vault runs in dev mode, Elasticsearch has no authentication, and Jenkins uses the host Docker socket.
- Jenkins holds the signing key while it signs, so a compromised Jenkins could sign anything.
- The patcher only fixes vulnerabilities by changing the base image, not Python dependencies.
