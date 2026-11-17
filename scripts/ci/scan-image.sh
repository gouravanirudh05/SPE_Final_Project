#!/usr/bin/env bash
# Trivy scan of the LOCAL image (before push, so a failing image is never published).
# Writes trivy.json + scan-summary.json (counts taken from the report itself) and enforces:
#   normal branches : fail on any fixable CRITICAL
#   autofix/*       : strict mode, fail on any fixable HIGH or CRITICAL (proves the patch fixed it)
set -euo pipefail
: "${IMAGE_REPO:?}" "${SHORT_SHA:?}"
image="$IMAGE_REPO:$SHORT_SHA"
trivy image --quiet --ignore-unfixed --severity HIGH,CRITICAL --scanners vuln \
  --format json -o trivy.json "$image"

count() { jq --arg s "$1" '[.Results[]?.Vulnerabilities[]? | select(.Severity == $s)] | length' trivy.json; }
critical=$(count CRITICAL); high=$(count HIGH)
jq -n --arg image "$image" --arg sha "$SHORT_SHA" --arg branch "${BRANCH:-}" \
  --argjson critical "$critical" --argjson high "$high" \
  --arg time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --arg base "$(sed -n '1s/^ARG BASE_IMAGE=//p' app/Dockerfile)" \
  --argjson ids "$(jq -c '[.Results[]?.Vulnerabilities[]? | .VulnerabilityID] | unique' trivy.json)" \
  '{scanner: "trivy", critical: $critical, high: $high, image: $image, gitSha: $sha,
    branch: $branch, baseImage: $base, ignoreUnfixed: true, vulnerabilityIds: $ids, time: $time}' \
  > scan-summary.json

echo "trivy (fixable): CRITICAL=$critical HIGH=$high  base=$(jq -r .baseImage scan-summary.json)"
jq -r '.Results[]?.Vulnerabilities[]? | "  \(.Severity)\t\(.VulnerabilityID)\t\(.PkgName) \(.InstalledVersion) -> \(.FixedVersion)"' trivy.json | sort -u | head -40

if [[ "${IS_AUTOFIX:-false}" == "true" ]]; then
  if (( critical + high > 0 )); then
    echo "SCAN GATE (strict, autofix): FAIL, $critical CRITICAL + $high HIGH fixable remain"; exit 1
  fi
  echo "SCAN GATE (strict, autofix): PASS, zero fixable HIGH/CRITICAL"
else
  if (( critical > 0 )); then
    echo "SCAN GATE: FAIL, $critical fixable CRITICAL vulnerabilities"; exit 1
  fi
  echo "SCAN GATE: PASS, zero fixable CRITICAL"
fi
