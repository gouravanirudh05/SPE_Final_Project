# role: vault_bootstrap
Runs `scripts/vault-bootstrap.sh`: enables KV v2 at `secret/`, writes
`secret/zt/{dockerhub,github-jenkins,github-patcher,cosign}` (only when values differ),
generates the Cosign key pair once (public key → `security/cosign.pub`), and configures
AppRoles `jenkins` / `patcher` (policies in `compose/vault/policies/`, token TTL 15m/30m)
with stable custom role_id/secret_id stored in `.secrets/`. Rotate: `-e rotate=true`.
Tags: `vault_bootstrap`. Nothing secret is ever printed.
