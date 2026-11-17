# role: kyverno_policies
Applies `k8s/kyverno-policies/*.yaml` (rendered by `scripts/render-policies.sh`) **with the
admin kubeconfig only**: Jenkins' `jenkins-deployer` cannot read or change policies.
`-e kyverno_mode=Audit|Enforce` rewrites every rule's `failureAction` (Audit first, then Enforce).
Asserts the embedded public key matches `security/cosign.pub`. Tags: `kyverno_policies`.
