#!/usr/bin/env bash
# Attack B: image signed, but with an attacker's key instead of ours.
source "$(dirname "$0")/lib.sh"
say "Attack B: signed with the wrong key"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
(cd "$tmp" && COSIGN_PASSWORD='' cosign generate-key-pair >/dev/null 2>&1)
printf 'FROM %s\nLABEL zt.attack=wrongkey\n' "$(current_ref)" | docker build -q -t "$REPO:attack-wrongkey" - >/dev/null
ref=$(push_ref "$REPO:attack-wrongkey")
COSIGN_PASSWORD='' cosign sign --key "$tmp/cosign.key" --new-bundle-format=false --tlog-upload=false \
  --use-signing-config=false --yes "$ref" 2>&1 | grep -vi deprecated
echo "signed $ref with a throwaway attacker key"
attempt wrongkey attack-wrongkey "$ref"
