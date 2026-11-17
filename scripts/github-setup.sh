#!/usr/bin/env bash
# Idempotent GitHub repo setup using the operator's `gh` login (admin), never the bot PATs:
#   - push webhook -> $WEBHOOK_PUBLIC_URL/github-webhook/
#   --protect : branch protection on main requiring status check "jenkins/pipeline"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a
# shellcheck disable=SC1091
source "$ROOT/.env"
set +a
REPO="$GITHUB_OWNER/$GITHUB_REPO"
HOOK_URL="$WEBHOOK_PUBLIC_URL/github-webhook/"

id=$(gh api "repos/$REPO/hooks" --jq ".[] | select(.config.url == \"$HOOK_URL\") | .id" | head -1)
if [[ -z "$id" ]]; then
  gh api -X POST "repos/$REPO/hooks" --input - >/dev/null <<JSON
{"name":"web","active":true,"events":["push"],
 "config":{"url":"$HOOK_URL","content_type":"json","insecure_ssl":"0"}}
JSON
  echo "CHANGED: created webhook -> $HOOK_URL"
else
  echo "ok: webhook exists (id $id)"
fi

if [[ "${1:-}" == "--protect" ]]; then
  gh api -X PUT "repos/$REPO/branches/main/protection" --input - >/dev/null <<'JSON'
{"required_status_checks":{"strict":false,"checks":[{"context":"jenkins/pipeline"}]},
 "enforce_admins":false,"required_pull_request_reviews":null,"restrictions":null,
 "allow_force_pushes":false,"allow_deletions":false}
JSON
  echo "ok: main requires status check jenkins/pipeline"
fi
