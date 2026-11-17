#!/usr/bin/env bash
# Shared helpers for simulation scripts (sourced). Uses the ADMIN kubeconfig: the simulation
# plays the role of "the vulnerability database publishing new CVEs", not of the pipeline.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SIM="$ROOT/simulation"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/zt-admin.yaml}"
export LOGSTASH_URL="${LOGSTASH_URL:-http://localhost:8085}"
CM=trivy-operator-trivy-config
# shellcheck disable=SC2016  # literal backticks in a comment header
export EMBARGO_HEADER='# Patcher-side embargo (fallback, Handout B5). CVE IDs listed here are invisible to the
# exporter/patcher until `simulate-cve.sh --fallback` empties it. Empty in primary mode.'

say() { printf '\033[1;36m== %s\033[0m\n' "$*"; }

set_ignore_list() { # set_ignore_list "<newline-separated ids>"
  local data
  data=$(jq -cn --arg v "$1" '{data: {"trivy.ignoreFile": $v}}')
  kubectl -n trivy-system patch configmap "$CM" --type merge -p "$data" >/dev/null
}

force_rescan() {
  # Delete reports, then restart the operator (re-queues every workload, including scans whose
  # job failed earlier: trivy-operator 0.31 does not retry those). Verify a fresh report for the
  # ACTIVE ReplicaSet appears; retry the restart up to 3 times (transient DB-download or
  # ConfigMap-subPath races were observed, see docs/decisions.md).
  kubectl -n prod delete vulnerabilityreports --all --ignore-not-found >/dev/null
  local attempt rs
  for attempt in 1 2 3; do
    kubectl -n trivy-system rollout restart deploy/trivy-operator >/dev/null
    kubectl -n trivy-system rollout status deploy/trivy-operator --timeout=120s >/dev/null
    for _ in $(seq 24); do
      rs=$(kubectl -n prod get rs -l app=zt-app -o json | jq -r '.items[] | select(.status.replicas > 0) | .metadata.name' | head -1)
      if kubectl -n prod get vulnerabilityreports -l "trivy-operator.resource.name=$rs" -o name 2>/dev/null | grep -q .; then
        echo "fresh VulnerabilityReport for $rs (attempt $attempt)"
        return 0
      fi
      sleep 5
    done
    echo "no report after 120s (attempt $attempt); restarting trivy-operator again"
  done
  echo "WARNING: rescan did not produce a report; check trivy-operator logs" >&2
  return 1
}

emit() { # emit <type> <message>
  local body
  body=$(jq -cn --arg t "$1" --arg m "$2" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" \
    '{"@timestamp": $ts, event: {dataset: "security", type: $t, outcome: "unknown"},
      service: {name: "simulation"}, message: $m}')
  curl -s -m 5 -o /dev/null -XPOST "$LOGSTASH_URL" -H 'content-type: application/json' -d "$body" || true
}
