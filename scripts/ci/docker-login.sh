#!/usr/bin/env bash
# Log in to Docker Hub with credentials from Vault into the per-build DOCKER_CONFIG.
set -euo pipefail
# shellcheck source=scripts/ci/lib.sh
source "$(dirname "$0")/lib.sh"
: "${DOCKER_CONFIG:?}"
install -d -m 700 "$DOCKER_CONFIG"
[[ -f "$DOCKER_CONFIG/config.json" ]] || echo '{}' > "$DOCKER_CONFIG/config.json"
user="$(vault_get secret/zt/dockerhub username)"
vault_get secret/zt/dockerhub token | docker login -u "$user" --password-stdin docker.io >/dev/null
echo "docker login: ok ($user)"
