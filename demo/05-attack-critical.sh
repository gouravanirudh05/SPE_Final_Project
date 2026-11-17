#!/usr/bin/env bash
# Attack D: built from a CRITICAL-laden base and signed with the REAL key (fetched from Vault
# with the jenkins AppRole), with a TRUTHFUL scan attestation. The signature verifies; the
# attestation condition (critical == 0) is what blocks it.
source "$(dirname "$0")/lib.sh"
say "Attack D: signed with the real key, but the attested scan shows CRITICAL vulns"
BAD_BASE="${BAD_BASE:-python:3.12.0-slim}"
tmp=$(mktemp -d); trap 'shred -u "$tmp"/cosign.key 2>/dev/null; rm -rf "$tmp"' EXIT
docker build -q -t "$REPO:attack-critical" --build-arg BASE_IMAGE="$BAD_BASE" \
  --build-arg GIT_SHA=attack-critical "$ROOT/app" >/dev/null
trivy image --quiet --ignore-unfixed --severity HIGH,CRITICAL --scanners vuln -f json \
  -o "$tmp/trivy.json" "$REPO:attack-critical"
crit=$(jq '[.Results[]?.Vulnerabilities[]? | select(.Severity=="CRITICAL")] | length' "$tmp/trivy.json")
high=$(jq '[.Results[]?.Vulnerabilities[]? | select(.Severity=="HIGH")] | length' "$tmp/trivy.json")
jq -n --argjson c "$crit" --argjson h "$high" --arg b "$BAD_BASE" \
  '{scanner:"trivy", critical:$c, high:$h, baseImage:$b, gitSha:"attack-critical"}' > "$tmp/summary.json"
echo "truthful scan of base $BAD_BASE: CRITICAL=$crit HIGH=$high"
ref=$(push_ref "$REPO:attack-critical")
export VAULT_ADDR=http://127.0.0.1:8200
VT=$(VAULT_TOKEN='' vault write -field=token auth/approle/login \
  role_id="$(cat "$ROOT/.secrets/vault-jenkins-role-id")" secret_id="$(cat "$ROOT/.secrets/vault-jenkins-secret-id")")
( umask 077; VAULT_TOKEN=$VT vault kv get -field=private_key secret/zt/cosign > "$tmp/cosign.key" )
COSIGN_PASSWORD=$(VAULT_TOKEN=$VT vault kv get -field=password secret/zt/cosign); export COSIGN_PASSWORD
f=(--key "$tmp/cosign.key" --new-bundle-format=false --tlog-upload=false --use-signing-config=false --yes)
cosign sign "${f[@]}" "$ref" 2>&1 | grep -vi deprecated
cosign attest "${f[@]}" --type https://zt-gate.local/scan-summary/v1 --predicate "$tmp/summary.json" "$ref" 2>&1 | grep -vi deprecated
unset COSIGN_PASSWORD VT
echo "signature check with our public key:"
cosign verify --key "$ROOT/security/cosign.pub" --insecure-ignore-tlog=true "$ref" >/dev/null 2>&1 \
  && echo "  signature VALID (real key)" || echo "  signature invalid"
attempt critical attack-critical "$ref"
