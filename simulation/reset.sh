#!/usr/bin/env bash
# Restore the demo baseline (repeatable): T0 ignore list, OLD base deployed, fresh reports,
# exporter/patcher state cleared, open autofix PRs closed. --fallback: baseline uses the embargo file instead of the ignore list.
# shellcheck source=simulation/lib.sh
source "$(dirname "$0")/lib.sh"
fallback=false; [[ "${1:-}" == "--fallback" ]] && fallback=true
OLD=$(jq -r .old.image "$SIM/selection.json")

# Stop the tools first: a running patcher would re-save its old state over the cleared file, or
# open a PR from a report that has not been deleted yet. They restart once the baseline holds.
docker stop zt-patcher zt-exporter >/dev/null

say "1/4 ignore list / embargo back to T0"
if $fallback; then
  set_ignore_list ""
  { printf '%s\n' "$EMBARGO_HEADER"; cat "$SIM/baseline-ignore.txt"; } > "$SIM/embargo.txt"
  echo "fallback baseline: embargo.txt holds $(wc -l < "$SIM/baseline-ignore.txt") IDs"
else
  set_ignore_list "$(cat "$SIM/baseline-ignore.txt")"
  printf '%s\n' "$EMBARGO_HEADER" > "$SIM/embargo.txt"
  echo "ignore list restored: $(paste -sd' ' "$SIM/baseline-ignore.txt")"
fi

say "2/4 app/Dockerfile base -> OLD"
cd "$ROOT"
git fetch -q origin main
if [[ "$(git show origin/main:app/Dockerfile | head -1)" == "ARG BASE_IMAGE=$OLD" ]]; then
  echo "main already builds from OLD"
else
  git switch -q main && git pull -q --ff-only origin main
  sed -i "1s|.*|ARG BASE_IMAGE=$OLD|" app/Dockerfile
  git commit -q -m "chore(demo): reset base image to OLD for the simulated-CVE demo" app/Dockerfile
  git push -q origin main
  echo "pushed reset commit $(git rev-parse --short=7 HEAD); waiting for the pipeline to deploy it"
  want=$(git rev-parse --short=7 HEAD)
  for _ in $(seq 120); do
    [[ "$(curl -s -m 3 localhost:30080/version | jq -r .version 2>/dev/null)" == "$want" ]] && break
    sleep 5
  done
  curl -s localhost:30080/version; echo
fi

say "3/4 clear exporter + patcher state; close open autofix PRs (operator's gh login)"
docker run --rm -u "$(id -u)" -v zt_tools-state:/state --entrypoint rm zt-tools:0.1.0 -f /state/exporter.json /state/patcher.json
repo=$(git -C "$ROOT" remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
for n in $(gh pr list -R "$repo" --state open --json number,headRefName \
             --jq '.[] | select(.headRefName | startswith("autofix/")) | .number'); do
  gh pr close "$n" -R "$repo" --delete-branch --comment "Closed by simulation/reset.sh (demo reset)" >/dev/null
  echo "closed autofix PR #$n"
done
for b in $(gh api "repos/$repo/branches?per_page=100" --jq '.[].name | select(startswith("autofix/"))'); do
  gh api -X DELETE "repos/$repo/git/refs/heads/$b" >/dev/null && echo "deleted branch $b"
done

say "4/4 force a fresh scan"
force_rescan
docker start zt-exporter zt-patcher >/dev/null
emit demo_reset "demo baseline restored (OLD base, T0 ignore list)"
