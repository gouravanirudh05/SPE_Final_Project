#!/usr/bin/env bash
# Full demo (Handout Part D). PAUSE=0 runs unattended. Baseline first: `make reset`.
source "$(dirname "$0")/lib.sh"
PAUSE="${PAUSE:-1}"; fails=0
step() {
  say "$1"; shift
  [[ "$PAUSE" == 1 ]] && read -r -p "   [Enter to run] " _
  "$@" || { echo "STEP FAILED: $*"; fails=$(( fails + 1 )); }
}
# shellcheck disable=SC2329  # invoked through step()
artifacts() {
  local ref; ref=$(current_ref)
  echo "running: $ref"
  cosign verify --key "$ROOT/security/cosign.pub" --insecure-ignore-tlog=true "$ref" 2>&1 | grep 'verified against' || return 1
  cosign verify-attestation --key "$ROOT/security/cosign.pub" --insecure-ignore-tlog=true \
    --type https://zt-gate.local/scan-summary/v1 "$ref" 2>/dev/null |
    jq -ec '.payload|@base64d|fromjson|.predicate|{critical, high, gitSha, baseImage}'
}
# shellcheck disable=SC2329  # invoked through step()
denials() {
  curl -s 'localhost:9200/spe-security-*/_search?size=6&sort=@timestamp:desc&q=event.type:admission_denied' |
    jq -er '.hits.hits[]._source|"\(."@timestamp") \(.message|.[0:120])"'
}
# Refuse to start on a partial stack. systemctl never socket-activates a stopped Docker.
systemctl is-active -q docker k3s || { echo "Docker or k3s is stopped"; exit 2; }
for c in zt-vault zt-elasticsearch zt-logstash zt-jenkins zt-ngrok zt-exporter zt-patcher; do
  [[ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" == true ]] || { echo "$c is not running: make up"; exit 2; }
done
step "1. Normal change through the pipeline" "$ROOT/demo/01-normal-change.sh"
step "2. Supply-chain artifacts of the running image" artifacts
for s in 02-attack-unsigned 03-attack-wrongkey 04-attack-tampered 05-attack-critical 06-attack-foreign; do
  step "3. $s" "$ROOT/demo/$s.sh"
done
step "4. Denials in ELK (Kibana: zt-gate-heal Overview)" denials
step "5-7. Self-healing closed loop" "$ROOT/demo/07-simulate-cve.sh"
if [[ "${WITH_HPA:-1}" == 1 ]]; then step "8. HPA under load" "$ROOT/demo/hpa-load.sh" -d 150; fi
say "demo finished, failed steps: $fails"
exit "$fails"
