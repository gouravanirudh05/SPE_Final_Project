#!/usr/bin/env bash
# Return to the demo baseline (OLD base deployed, CVEs hidden, no open autofix PRs).
exec "$(dirname "$0")/../simulation/reset.sh" "$@"
