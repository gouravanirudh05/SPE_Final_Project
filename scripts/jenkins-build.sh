#!/usr/bin/env bash
# Trigger the zt-gate-heal job via the Jenkins REST API (crumb + basic auth). No secrets printed.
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
curl -fs "${auth[@]}" -H "$crumb" -X POST "$J/job/zt-gate-heal/build" -o /dev/null -w 'triggered: HTTP %{http_code}\n'
