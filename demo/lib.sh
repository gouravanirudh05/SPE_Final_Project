#!/usr/bin/env bash
# Shared helpers for demo scripts (sourced). Uses the ADMIN kubeconfig on purpose: the gate
# must hold even for a cluster admin creating pods directly.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
# shellcheck disable=SC1091
source "$ROOT/.env"
set +a
export PATH="$ROOT/.tools/bin:$PATH"
export DOCKER_CONFIG="$ROOT/.secrets/docker"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/zt-admin.yaml}"
export REPO="docker.io/$DOCKERHUB_USER/zt-app"
LOGSTASH_URL="${LOGSTASH_URL:-http://localhost:8085}"

say()  { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
k()    { kubectl -n prod "$@"; }
pods() { k get pods -o name | sort; }

# Currently deployed (legitimate, signed) image digest reference.
current_ref() { k get deploy zt-app -o jsonpath='{.spec.template.spec.containers[0].image}'; }

# push_ref <local-tag> -> prints repo@sha256:... of the pushed image
push_ref() {
  local d
  d=$(docker push "$1" | grep -oE 'digest: sha256:[0-9a-f]{64}' | tail -1 | cut -d' ' -f2)
  echo "${1%:*}@$d"
}

# Pod manifest that satisfies every hardening rule, so only the rule under test can fail.
pod_yaml() {
  local name="$1" image="$2"
  cat <<YAML
apiVersion: v1
kind: Pod
metadata:
  name: $name
  labels: { demo: attack }
spec:
  automountServiceAccountToken: false
  securityContext: { runAsNonRoot: true, runAsUser: 10001, seccompProfile: { type: RuntimeDefault } }
  containers:
    - name: c
      image: $image
      resources:
        requests: { cpu: 10m, memory: 16Mi }
        limits: { cpu: 50m, memory: 64Mi }
      securityContext: { allowPrivilegeEscalation: false, capabilities: { drop: [ALL] } }
YAML
}

emit_denial() { # emit_denial <scenario> <image> <message>
  local body
  body=$(jq -cn --arg s "$1" --arg img "$2" --arg m "$3" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" '
    {"@timestamp": $ts, event: {dataset: "security", type: "admission_denied", outcome: "failure"},
     service: {name: "kyverno"}, source: "client", scenario: $s,
     image: {repo: ($img | split("@")[0] | split(":")[0:2] | join(":")), ref: $img,
             digest: ($img | capture("@(?<d>sha256:[0-9a-f]+)").d? // "")},
     kyverno: {rules: ([$m | scan("(?<p>[a-z-]+):\\s*\\n?\\s*(?<r>(autogen-)?[a-z-]+):") | .[1]] | unique)},
     message: $m}')
  curl -s -m 5 -o /dev/null -XPOST "$LOGSTASH_URL" -H 'content-type: application/json' -d "$body" || true
}

# attempt <scenario> <pod-name> <image>: create the pod, expect a Kyverno denial.
attempt() {
  local scenario="$1" name="$2" image="$3" before after out rc
  before=$(pods)
  say "kubectl create pod $name in prod (image: $image)"
  set +e
  out=$(pod_yaml "$name" "$image" | k create -f - 2>&1); rc=$?
  set -e
  echo "$out"
  echo "exit code: $rc"
  after=$(pods)
  if [[ $rc -ne 0 && "$out" == *"denied the request"* ]]; then
    emit_denial "$scenario" "$image" "$out"
    [[ "$before" == "$after" ]] && echo "cluster unchanged: prod pod set identical (${before//$'\n'/ })"
    echo "RESULT: DENIED by Kyverno ✔"
    return 0
  fi
  k delete pod "$name" --ignore-not-found >/dev/null 2>&1 || true
  echo "RESULT: NOT DENIED ✘ (gate failure)"; return 1
}
