# Decisions log (append-only)

Format: `date — phase — decision — rationale`.

- 2026-11-16 — P0 — Adopt every decision in Handout §A4 as-is. — Already fixed by the project plan.
- 2026-11-16 — P0 — GitHub repo `gouravanirudh05/SPE_Final_Project` stays private. Branch protection relies on the owner's GitHub Pro plan. — The owner chose this. Protection on private repos needs Pro.
- 2026-11-16 — P0 — Webhook tunnel is ngrok. — It was already installed. A static ngrok domain keeps the webhook URL stable across restarts.
- 2026-11-16 — P0 — Vault runs in `dev` mode. — Fewest moving parts. `make up` re-seeds it idempotently. Trade-off: data is lost when Vault restarts.
- 2026-11-16 — P0 — `HOST_IP` defaults to the docker0 bridge IP `172.17.0.1` rather than the Wi-Fi IP. — The Wi-Fi IP is assigned by DHCP and changes. docker0 is stable and reachable from k3s pods, which run in the host network namespace's routing table.
- 2026-11-16 — P0 — Supply-chain and lint CLIs are installed without root, into the git-ignored `.tools/bin` (binaries) and `.venv-tools` (Python tools, via uv), by `scripts/install-tools.sh`. — These are reproducible, pinned and per-repo. They don't touch system packages.
- 2026-11-16 — P0 — The host has 14 GiB RAM, under the recommended 16 GB. Minikube and the unrelated mini-project containers are stopped while this project runs. Elasticsearch heap stays at 512m. — Respects the §B8 budget.
- 2026-11-16 — P1 — gunicorn runs with `--no-control-socket` and `--worker-tmp-dir /dev/shm`. — gunicorn 26's control socket writes under `$HOME`, which breaks `readOnlyRootFilesystem` and emits non-JSON error lines.
- 2026-11-16 — P1 — The Makefile sets a project-local `DOCKER_CONFIG=.secrets/docker` (git-ignored). — The host's Docker Desktop credential helper needs an interactive gpg passphrase, which blocks automation. A project-scoped config also keeps the Docker Hub token out of the user's global config.
- 2026-11-17 — P2 — `group_vars` moved to `ansible/inventory/group_vars/`. — Ansible only loads group_vars that sit next to the inventory or the playbook.
- 2026-11-17 — P2 — **Incident and fix:** the first `docker` role used a "daemon unreachable ⇒ install docker.io" check. The host's Docker CE daemon was stopped after a reboot, so the role installed Ubuntu's `docker.io`, and apt removed `docker-ce`, `docker-ce-cli`, `containerd.io` and `docker-desktop`. Docker CE was restored from the cached original debs at the same versions, and `/var/lib/docker` was untouched. The role now never installs when any Docker distribution package is present: it only starts the service. — A stopped service must never trigger a package install.
- 2026-11-17 — P2 — The k3s node IP is the Wi-Fi address (DHCP). The API is reached through `host.docker.internal`, which `/etc/hosts` and the Compose `host-gateway` both map to the docker0 bridge IP `172.17.0.1`. That address is in the cert SANs, so a Wi-Fi IP change doesn't break kubeconfigs. — It's a stable endpoint for the host and the containers.
- 2026-11-17 — P2 — The `docker` role enables `docker.service` at boot. — The stack needs the native engine running after every reboot. It was previously disabled, which caused the incident above.
- 2026-11-17 — P3 — The Docker Hub user is `gouravanirudh05`, not `gouravanirudh`. The repo `zt-app` was created public by the first push, because the PAT can't create repos through the API.
- 2026-11-17 — P3 — The Deployment has no `replicas` field, so the HPA (min 2, max 6) owns the replica count and redeploys don't reset scaling. The namespace is owned by `kube_access`, not `app_deploy`, because the deployer identity can't create namespaces by design.
- 2026-11-17 — P3 — `docker inspect` RepoDigests omit the `docker.io/` prefix. Deploy refs are normalized to `docker.io/<user>/zt-app@sha256:…` so the later restrict-registry policy matches exactly.
