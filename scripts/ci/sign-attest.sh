#!/usr/bin/env bash
# Sign the pushed image BY DIGEST and attach two attestations, with the Cosign key from Vault:
#   - predicate https://zt-gate.local/scan-summary/v1  (scan-summary.json)
#   - SPDX SBOM (--type spdxjson)
# Legacy signature/attestation format (.sig/.att tags), no transparency log (local lab):
# the combination Kyverno's verifyImages consumes (see docs/decisions.md, P7).
set -euo pipefail
# shellcheck source=scripts/ci/lib.sh
source "$(dirname "$0")/lib.sh"
: "${IMAGE_REF:?}"
[[ "$IMAGE_REF" == *@sha256:* ]] || { echo "refusing to sign a non-digest reference"; exit 1; }

key="$CI_SECRETS/cosign.key"
( umask 077; vault_get secret/zt/cosign private_key > "$key" )
COSIGN_PASSWORD="$(vault_get secret/zt/cosign password)"
export COSIGN_PASSWORD
trap 'shred -u "$key" 2>/dev/null || rm -f "$key"; unset COSIGN_PASSWORD' EXIT

flags=(--key "$key" --new-bundle-format=false --tlog-upload=false --use-signing-config=false --yes)
cosign sign "${flags[@]}" "$IMAGE_REF" 2>&1 | grep -v -i deprecated
cosign attest "${flags[@]}" --type https://zt-gate.local/scan-summary/v1 \
  --predicate scan-summary.json "$IMAGE_REF" 2>&1 | grep -v -i deprecated
cosign attest "${flags[@]}" --type spdxjson --predicate sbom.spdx.json "$IMAGE_REF" 2>&1 | grep -v -i deprecated
echo "signed + attested: $IMAGE_REF"
