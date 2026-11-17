#!/usr/bin/env bash
# Idempotently create the `spe-*` data view and import saved objects (dashboards.ndjson).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
KIBANA="${KIBANA_URL:-http://localhost:5601}"
hdr=(-H "kbn-xsrf: true")

for _ in $(seq 60); do
  curl -fs "$KIBANA/api/status" | grep -q '"level":"available"' && break
  sleep 5
done

# Data view spe-* with a fixed id so re-runs overwrite instead of duplicating.
curl -fs "${hdr[@]}" -H 'Content-Type: application/json' -X POST \
  "$KIBANA/api/data_views/data_view" -d '{
    "override": true,
    "data_view": { "id": "spe-all", "title": "spe-*", "name": "spe-* (all zt-gate-heal events)",
                   "timeFieldName": "@timestamp" } }' >/dev/null
curl -fs "${hdr[@]}" -H 'Content-Type: application/json' -X POST \
  "$KIBANA/api/data_views/default" -d '{"data_view_id":"spe-all","force":true}' >/dev/null
echo "data view spe-* ready"

if [[ -s "$ROOT/elk/kibana/dashboards.ndjson" ]]; then
  curl -fs "${hdr[@]}" -X POST "$KIBANA/api/saved_objects/_import?overwrite=true" \
    --form file=@"$ROOT/elk/kibana/dashboards.ndjson" | jq -c '{success, successCount}'
fi
