# role: kyverno
Installs Kyverno with Helm (chart pinned in group_vars, values in `k8s/kyverno-values.yaml`).
Admission webhooks are scoped to namespaces labelled `zt-gate=enforced`, so system and
security namespaces are never gated. Policies are applied separately by `kyverno_policies`
(`make policies`, admin kubeconfig only). Tags: `kyverno`.
