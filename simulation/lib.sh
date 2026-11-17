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
  kubectl -n prod delete vulnerabilityreports --all --ignore-not-found >/dev/null
  echo "deleted VulnerabilityReports in prod -> Trivy Operator rescans the running workload"
}

emit() { # emit <type> <message>
  local body
  body=$(jq -cn --arg t "$1" --arg m "$2" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" \
    '{"@timestamp": $ts, event: {dataset: "security", type: $t, outcome: "unknown"},
      service: {name: "simulation"}, message: $m}')
  curl -s -m 5 -o /dev/null -XPOST "$LOGSTASH_URL" -H 'content-type: application/json' -d "$body" || true
}
