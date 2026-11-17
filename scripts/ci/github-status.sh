#!/usr/bin/env bash
# github-status.sh <state: pending|success|failure|error> <description>
# Sets commit status context "jenkins/pipeline" on GIT_COMMIT (the gate the patcher waits on).
set -euo pipefail
# shellcheck source=scripts/ci/lib.sh
source "$(dirname "$0")/lib.sh"
state="$1"; desc="${2:0:139}"
token="$(vault_get secret/zt/github-jenkins token)"
body=$(jq -cn --arg s "$state" --arg d "$desc" --arg u "${BUILD_URL:-}" \
  '{state: $s, context: "jenkins/pipeline", description: $d} + (if $u == "" then {} else {target_url: $u} end)')
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST \
  -H "Authorization: Bearer $token" -H 'Accept: application/vnd.github+json' \
  "https://api.github.com/repos/${GITHUB_REPOSITORY:?}/statuses/${GIT_COMMIT:?}" -d "$body")
unset token
echo "github status jenkins/pipeline=$state on ${GIT_COMMIT:0:7}: HTTP $code"
[[ "$code" == "201" ]]
