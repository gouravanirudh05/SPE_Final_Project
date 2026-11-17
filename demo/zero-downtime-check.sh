#!/usr/bin/env bash
# Poll the app every 100 ms and count HTTP status codes. Exit 1 if any non-200 is seen.
# Usage: demo/zero-downtime-check.sh [-d SECONDS] [-u URL]
#   -d  duration in seconds (default 120); 0 = until Ctrl-C
set -uo pipefail
URL="http://localhost:30080/"
DURATION=120
while getopts "d:u:" opt; do
  case "$opt" in
    d) DURATION="$OPTARG" ;;
    u) URL="$OPTARG" ;;
    *) echo "usage: $0 [-d seconds] [-u url]"; exit 2 ;;
  esac
done

declare -A counts=()
total=0
start=$(date +%s)
report() {
  echo
  echo "zero-downtime-check: $total requests to $URL in $(( $(date +%s) - start ))s"
  non200=0
  for code in "${!counts[@]}"; do
    printf '  HTTP %s: %d\n' "$code" "${counts[$code]}"
    [[ "$code" != "200" ]] && non200=$(( non200 + counts[$code] ))
  done
  echo "  non-200: $non200"
  if [[ $non200 -eq 0 ]]; then echo "RESULT: PASS (zero downtime)"; else echo "RESULT: FAIL"; fi
  exit $(( non200 > 0 ? 1 : 0 ))
}
trap report INT TERM

while :; do
  code=$(curl -s -o /dev/null -m 2 -w '%{http_code}' "$URL" || true)
  counts[$code]=$(( ${counts[$code]:-0} + 1 ))
  total=$(( total + 1 ))
  if [[ "$DURATION" -gt 0 && $(( $(date +%s) - start )) -ge "$DURATION" ]]; then report; fi
  sleep 0.1
done
