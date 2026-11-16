#!/usr/bin/env bash
# Expose Jenkins (:8080) over HTTPS with ngrok for GitHub webhooks.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
set -a; source "$ROOT/.env"; set +a
: "${NGROK_AUTHTOKEN:?set NGROK_AUTHTOKEN in .env}"
ngrok config add-authtoken "$NGROK_AUTHTOKEN" >/dev/null
if [[ -n "${NGROK_DOMAIN:-}" ]]; then
  exec ngrok http --url="$NGROK_DOMAIN" 8080 --log=stdout --log-level=warn
else
  exec ngrok http 8080 --log=stdout --log-level=warn
fi
