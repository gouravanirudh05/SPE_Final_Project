# role: k3s
Installs the pinned k3s release (Traefik disabled; TLS SANs include `host.docker.internal`
and `host_ip` so Compose containers can reach the API), waits for Ready, exports the admin
kubeconfig to `~/.kube/zt-admin.yaml`, and waits for metrics-server (needed by the HPA).
Re-runs are no-ops unless the pinned version or config changes. Tags: `k3s`. Needs become.
