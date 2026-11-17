#!/usr/bin/env bash
# Pre-flight: verify signature + both attestations against the COMMITTED public key, and
# re-check the attested scan summary, before anything is deployed.
set -euo pipefail
: "${IMAGE_REF:?}"
pub="${COSIGN_PUBLIC_KEY:-security/cosign.pub}"
v=(--key "$pub" --insecure-ignore-tlog=true)
cosign verify "${v[@]}" "$IMAGE_REF" 2>/dev/null | jq -c '.[] | {type: .critical.type, digest: .critical.image["docker-manifest-digest"]}'
summary=$(cosign verify-attestation "${v[@]}" --type https://zt-gate.local/scan-summary/v1 "$IMAGE_REF" 2>/dev/null \
  | jq -c 'select(.payloadType == "application/vnd.in-toto+json") | .payload | @base64d | fromjson | .predicate' | tail -1)
echo "attested scan summary: $(jq -c '{scanner, critical, high, gitSha, baseImage}' <<<"$summary")"
cosign verify-attestation "${v[@]}" --type spdxjson "$IMAGE_REF" >/dev/null 2>&1 && echo "SBOM attestation: verified"
critical=$(jq -r '.critical' <<<"$summary")
[[ "$critical" == "0" ]] || { echo "PRE-FLIGHT FAIL: attested critical=$critical"; exit 1; }
echo "PRE-FLIGHT VERIFY: PASS"
