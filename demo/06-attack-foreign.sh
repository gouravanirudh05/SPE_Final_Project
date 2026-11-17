#!/usr/bin/env bash
# Attack E: an image from a foreign registry/repository.
source "$(dirname "$0")/lib.sh"
say "Attack E: foreign image nginx:latest"
attempt foreign attack-foreign "nginx:latest"
