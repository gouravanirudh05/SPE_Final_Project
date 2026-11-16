# role: kube_access
Creates namespaces `prod` (labelled `zt-gate=enforced`) and `security`, the ServiceAccounts
`jenkins-deployer` (Role in `prod` only) and `tools-reader` (cluster-wide read-only on
security reports, events, pods), and writes token kubeconfigs to `.secrets/` with server
`https://host.docker.internal:6443`. Manifests live in `k8s/rbac/`. Tags: `kube_access`.
