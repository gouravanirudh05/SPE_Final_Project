#!/usr/bin/env bash
# emit-event.sh <type> <outcome> <message> [extra-json]
# Posts an ECS-like event (Handout §B6) to Logstash. Never fails the build.
set -uo pipefail
type="$1"; outcome="$2"; message="$3"; extra="${4:-}"
[[ -n "$extra" ]] || extra='{}'
digest="${IMAGE_REF:-}"; digest="${digest##*@}"
body=$(jq -cn \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" --arg type "$type" --arg outcome "$outcome" \
  --arg msg "$message" --arg sha "${SHORT_SHA:-}" --arg branch "${BRANCH:-}" \
  --arg repo "${IMAGE_REPO:-}" --arg digest "$digest" --arg build "${BUILD_NUMBER:-}" \
  --arg job "${JOB_NAME:-}" --argjson extra "$extra" '
  {
    "@timestamp": $ts,
    event: { dataset: "pipeline", type: $type, outcome: $outcome },
    service: { name: "jenkins" },
    git: { sha: $sha, branch: $branch },
    image: ({ repo: $repo, tag: $sha } + (if $digest == "" then {} else { digest: $digest } end)),
    ci: { job: $job, build_number: ($build | tonumber? // 0) },
    message: $msg
  } * $extra') || exit 0
curl -s -m 5 -o /dev/null -XPOST "${LOGSTASH_URL:-http://logstash:8085}" \
  -H 'content-type: application/json' -d "$body" || echo "warn: event $type not delivered"
exit 0
