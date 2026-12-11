#!/usr/bin/env bash
# Reload Jenkins configuration-as-code so credentials are re-read from Vault.
# Needed after every Vault (re)seed: Docker restarts Jenkins at boot before Vault is seeded,
# leaving JCasC with a missing or stale `github-checkout` credential (checkout then fails).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a
# shellcheck disable=SC1091
source "$ROOT/.env"
set +a
J="${JENKINS_URL:-http://localhost:8080}"
jar=$(mktemp); trap 'rm -f "$jar"' EXIT
auth=(-u "$JENKINS_ADMIN_USER:$JENKINS_ADMIN_PASSWORD" -c "$jar" -b "$jar")
crumb=$(curl -fs "${auth[@]}" "$J/crumbIssuer/api/json" | jq -r '.crumbRequestField + ":" + .crumb')
curl -fs "${auth[@]}" -H "$crumb" -X POST "$J/configuration-as-code/reload" -o /dev/null -w 'jcasc reload: HTTP %{http_code}\n'
