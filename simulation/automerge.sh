#!/usr/bin/env bash
# automerge.sh on|off: switch the patcher's auto-merge and recreate its container.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in on) v=true ;; off) v=false ;; *) echo "usage: $0 on|off"; exit 2 ;; esac
sed -i "s/^PATCHER_AUTOMERGE=.*/PATCHER_AUTOMERGE=$v/" .env
HOST_UID=$(id -u); HOST_GID=$(id -g); DOCKER_GID=$(getent group docker | cut -d: -f3)
PATCHER_AUTOMERGE=$v # an exported stale value would override --env-file
export PATCHER_AUTOMERGE HOST_UID HOST_GID DOCKER_GID DOCKER_CONFIG="$PWD/.secrets/docker"
docker compose --env-file .env -f compose/docker-compose.yml up -d --no-deps --no-build patcher 2>&1 | tail -1
