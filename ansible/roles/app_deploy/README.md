# role: app_deploy
Deploys zt-app **by digest** with the scoped `jenkins-deployer` kubeconfig: Deployment
(RollingUpdate maxUnavailable 0 / maxSurge 1, probes, requests+limits, restricted
securityContext, preStop sleep), NodePort Service `30080`, HPA 2→6 @ 50 % CPU, PDB
minAvailable 1. Fails the play unless `kubectl rollout status` succeeds.
Required: `-e image_ref=docker.io/<user>/zt-app@sha256:<64 hex>`. Optional: `app_version`.
The namespace is owned by `kube_access` (deployer cannot create namespaces).
