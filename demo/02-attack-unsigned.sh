#!/usr/bin/env bash
# Attack A: a modified app image pushed to OUR repo but never signed.
source "$(dirname "$0")/lib.sh"
say "Attack A: unsigned image"
printf 'FROM %s\nLABEL zt.attack=unsigned\n' "$(current_ref)" | docker build -q -t "$REPO:attack-unsigned" - >/dev/null
ref=$(push_ref "$REPO:attack-unsigned")
echo "pushed unsigned image: $ref"
attempt unsigned attack-unsigned "$ref"
