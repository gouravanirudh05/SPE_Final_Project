#!/usr/bin/env bash
# Check that required host tools exist and Docker is running. Prints versions.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$ROOT/.tools/bin:$ROOT/.venv-tools/bin:$PATH"
fail=0

check() {
  local name="$1"; shift
  if out="$("$@" 2>&1 | head -1)"; then
    printf '  %-16s %s\n' "$name" "$out"
  else
    printf '  %-16s MISSING\n' "$name"
    fail=1
  fi
}

echo "Required host tools:"
check git            git --version
check docker         docker --version
check "docker compose" docker compose version
check python3        python3 --version
check ansible        ansible --version
check kubectl        kubectl version --client
check helm           helm version --short
check jq             jq --version
check curl           curl --version
check make           make --version

echo "Docker daemon:"
if docker info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
  echo "  running (server $(docker info --format '{{.ServerVersion}}'))"
else
  echo "  NOT RUNNING or no permission on /var/run/docker.sock"; fail=1
fi

echo "Pinned project CLIs (make tools):"
for t in trivy syft cosign kyverno gitleaks vault; do
  if [[ -x "$ROOT/.tools/bin/$t" ]]; then printf '  %-16s installed\n' "$t"; else printf '  %-16s not installed (run: make tools)\n' "$t"; fi
done

echo "Resources:"
awk '/MemTotal/ {printf "  RAM total       %.1f GiB\n", $2/1048576} /MemAvailable/ {printf "  RAM available   %.1f GiB\n", $2/1048576}' /proc/meminfo
df -h "$ROOT" | awk 'NR==2 {print "  Disk free       " $4}'

if [[ ! -f "$ROOT/.env" ]]; then echo "WARNING: .env missing (cp .env.example .env)"; fi

exit "$fail"
