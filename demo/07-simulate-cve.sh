#!/usr/bin/env bash
# Closed loop: publish the simulated CVE, then watch detect -> PR -> CI -> merge -> rollout ->
# resolved with no human action. Requires PATCHER_AUTOMERGE=true and the baseline (reset.sh).
# Exit 0 only if cve_resolved is seen AND no request failed during the rollout.
source "$(dirname "$0")/lib.sh"
TIMEOUT="${TIMEOUT:-1800}"
[[ "$(docker exec zt-patcher printenv PATCHER_AUTOMERGE)" == true ]] || { echo "PATCHER_AUTOMERGE is not true"; exit 2; }
[[ -z "$(gh pr list -R "$GITHUB_OWNER/$GITHUB_REPO" --json headRefName --jq '.[].headRefName|select(startswith("autofix/"))')" ]] ||
  { echo "an autofix PR is already open: run make reset first"; exit 2; }
start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
zd=$(mktemp); trap 'rm -f "$zd"' EXIT
echo "before: $(current_ref)"
"$ROOT/demo/zero-downtime-check.sh" -d 0 >"$zd" 2>&1 & zpid=$!
"$ROOT/simulation/simulate-cve.sh"
events() {
  curl -s "localhost:9200/spe-remediation-*/_search?size=50&sort=@timestamp:asc" -H 'content-type: application/json' \
    -d "{\"query\":{\"range\":{\"@timestamp\":{\"gte\":\"$start\"}}}}" |
    jq -r '.hits.hits[]?._source | "\(."@timestamp") \(.event.type) pr=\(.remediation.pr_number // "-") mttr=\(.remediation.mttr_seconds // "-") \(.message)"'
}
seen=0; result=timeout; end=$(( $(date +%s) + TIMEOUT ))
while (( $(date +%s) < end )); do
  mapfile -t ev < <(events)
  for (( i = seen; i < ${#ev[@]}; i++ )); do echo "${ev[$i]}"; done
  seen=${#ev[@]}
  case "${ev[*]:-}" in
    *" cve_resolved "*) result=resolved; break ;;
    *" remediation_failed "*) result=failed; break ;;
  esac
  sleep 5
done
sleep 10; kill -TERM "$zpid"; zrc=0; wait "$zpid" || zrc=$?
cat "$zd"
echo "after:  $(current_ref)"; curl -s localhost:30080/version
echo "LOOP RESULT: $result"
[[ "$result" == resolved && "$zrc" -eq 0 ]]
