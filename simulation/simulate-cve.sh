#!/usr/bin/env bash
# Simulate "a vulnerability database update publishes new CVEs against the deployed base image"
# (Handout §B5). Primary: empty Trivy Operator's ignore list and force a rescan.
# --fallback: empty the patcher-side embargo.txt instead.
# shellcheck source=simulation/lib.sh
source "$(dirname "$0")/lib.sh"
mode=operator; [[ "${1:-}" == "--fallback" ]] && mode=embargo
ids=$(paste -sd' ' "$SIM/baseline-ignore.txt")
say "Simulating publication of: $ids"
if [[ "$mode" == embargo ]]; then
  printf '%s\n' "$EMBARGO_HEADER" > "$SIM/embargo.txt"
  echo "embargo.txt emptied (fallback mode)"
else
  set_ignore_list ""
  echo "Trivy Operator ignore list emptied"
fi
force_rescan
emit cve_published_simulated "simulated CVE publication ($mode): $ids"
say "Done. Expect a VulnerabilityReport with HIGH findings within ~1-2 min:"
echo "  kubectl -n prod get vulnerabilityreports -o wide"
