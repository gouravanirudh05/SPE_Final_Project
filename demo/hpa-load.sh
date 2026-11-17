#!/usr/bin/env bash
# Generate CPU load against /load and watch the HPA scale up, then back down.
# Usage: demo/hpa-load.sh [-d SECONDS] [-c CONCURRENCY]
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KUBECONFIG="${KUBECONFIG:-$HOME/.kube/zt-admin.yaml}"
URL="http://localhost:30080/load?ms=500"
DURATION=150
CONC=12
while getopts "d:c:" opt; do
  case "$opt" in
    d) DURATION="$OPTARG" ;;
    c) CONC="$OPTARG" ;;
    *) echo "usage: $0 [-d seconds] [-c concurrency]"; exit 2 ;;
  esac
done
k() { kubectl --kubeconfig "$KUBECONFIG" -n prod "$@"; }

echo "Before:"; k get hpa zt-app
pids=()
for _ in $(seq "$CONC"); do
  ( end=$(( $(date +%s) + DURATION )); while [[ $(date +%s) -lt $end ]]; do curl -s -o /dev/null "$URL"; done ) &
  pids+=($!)
done
trap 'kill "${pids[@]}" 2>/dev/null' EXIT INT TERM

max=0
end=$(( $(date +%s) + DURATION ))
while [[ $(date +%s) -lt $end ]]; do
  line=$(k get hpa zt-app --no-headers)
  replicas=$(k get deploy zt-app -o jsonpath='{.status.replicas}')
  (( replicas > max )) && max=$replicas
  printf '%s  replicas=%s  %s\n' "$(date +%T)" "$replicas" "$(awk '{print $3, $4}' <<<"$line")"
  sleep 10
done
kill "${pids[@]}" 2>/dev/null
echo "Peak replicas under load: $max"
echo "Load stopped. Scale-down follows after the HPA stabilization window (~60 s + metrics lag)."
[[ "$max" -gt 2 ]] && echo "RESULT: PASS (scaled above 2)" || { echo "RESULT: FAIL (did not scale above 2)"; exit 1; }
: "$ROOT"
