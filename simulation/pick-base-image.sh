#!/usr/bin/env bash
# Choose the OLD / NEW base-image pair for the simulated-CVE demo (Handout §B5, P9.1).
#   OLD = 0 CRITICAL and >= 1 fixable HIGH (passes the gate; Patcher will react)
#   NEW = nearest newer candidate with 0 fixable HIGH+CRITICAL (what the Patcher bumps to)
# Every candidate is scanned with the pinned Trivy; results land in simulation/scan-results/.
# Writes simulation/selection.json and simulation/baseline-ignore.txt (HIGH/CRITICAL IDs of OLD).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SIM="$ROOT/simulation"
export PATH="$ROOT/.tools/bin:$PATH" DOCKER_CONFIG="${DOCKER_CONFIG:-$ROOT/.secrets/docker}"
mkdir -p "$SIM/scan-results"
mapfile -t CANDS < <(sed -n 's/^  - //p' "$SIM/candidates.yaml")

rows='[]'
for img in "${CANDS[@]}"; do
  out="$SIM/scan-results/$(echo "$img" | tr '/:@' '___').json"
  trivy image --quiet --ignore-unfixed --severity HIGH,CRITICAL --scanners vuln \
    --format json -o "$out" "$img"
  row=$(jq -c --arg img "$img" '{image: $img,
      critical: ([.Results[]?.Vulnerabilities[]? | select(.Severity=="CRITICAL")] | length),
      high: ([.Results[]?.Vulnerabilities[]? | select(.Severity=="HIGH")] | length),
      ids: ([.Results[]?.Vulnerabilities[]? | .VulnerabilityID] | unique)}' "$out")
  printf '  %-75s CRITICAL=%-3s HIGH=%s\n' "$img" "$(jq .critical <<<"$row")" "$(jq .high <<<"$row")"
  rows=$(jq -c --argjson r "$row" '. + [$r]' <<<"$rows")
done

# Prefer the NEWEST valid OLD that has a clean newer candidate (smallest realistic jump).
sel=$(jq -c '
  . as $c | [range(0; length) as $i | $c[$i] | select(.critical == 0 and .high >= 1) |
    {i: $i, old: .,
     new: ([$c[($i+1):][] | select(.critical == 0 and .high == 0)] | first)} |
    select(.new != null)] | last' <<<"$rows")
if [[ "$sel" == "null" || -z "$sel" ]]; then
  echo "NO suitable OLD/NEW pair: widen candidates.yaml or use the embargo fallback (Handout B5)"; exit 1
fi
jq --arg t "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg tv "$(trivy --version | head -1)" '{
  selectedAt: $t, scanner: $tv,
  old: {image: .old.image, critical: .old.critical, high: .old.high, cves: .old.ids},
  new: {image: .new.image, critical: .new.critical, high: .new.high}}' <<<"$sel" > "$SIM/selection.json"
jq -r '.old.cves[]' "$SIM/selection.json" > "$SIM/baseline-ignore.txt"
echo
echo "OLD: $(jq -r .old.image "$SIM/selection.json")  (HIGH=$(jq .old.high "$SIM/selection.json"))"
echo "NEW: $(jq -r .new.image "$SIM/selection.json")  (clean)"
echo "baseline-ignore.txt: $(wc -l < "$SIM/baseline-ignore.txt") CVE IDs"
