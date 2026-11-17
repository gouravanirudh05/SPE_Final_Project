#!/usr/bin/env bash
# Poll APP_URL/version until it reports SHORT_SHA (timeout 120 s).
set -euo pipefail
: "${APP_URL:?}" "${SHORT_SHA:?}"
deadline=$(( $(date +%s) + ${SMOKE_TIMEOUT:-120} ))
while (( $(date +%s) < deadline )); do
  got=$(curl -s -m 3 "$APP_URL/version" | jq -r '.version // empty' 2>/dev/null || true)
  if [[ "$got" == "$SHORT_SHA" ]]; then
    echo "smoke test: /version == $SHORT_SHA"
    curl -s "$APP_URL/version"; echo
    exit 0
  fi
  echo "waiting: /version=${got:-<none>} want $SHORT_SHA"
  sleep 3
done
echo "smoke test FAILED"; exit 1
