#!/usr/bin/env bash
# Normal change: edit the banner, push to main, wait until the new version is live.
source "$(dirname "$0")/lib.sh"
cd "$ROOT"
[[ "$(git branch --show-current)" == main ]] || { echo "must be on main"; exit 2; }
git pull -q --ff-only origin main
text="Zero-Trust Supply Chain Gate: ${1:-demo $(date +%H:%M:%S)}"
sed -i "s|<h1 id=\"banner\">.*</h1>|<h1 id=\"banner\">$text</h1>|" app/src/templates/index.html
git commit -q -m "feat(p13): demo banner change" app/src/templates/index.html
git push -q origin main
want=$(git rev-parse --short=7 HEAD)
say "pushed $want; waiting for webhook -> Jenkins -> gate -> rollout"
end=$(( $(date +%s) + ${TIMEOUT:-600} ))
while (( $(date +%s) < end )); do
  if [[ "$(curl -s -m 3 localhost:30080/version | jq -r .version 2>/dev/null)" == "$want" ]]; then
    curl -s localhost:30080/version
    echo "RESULT: PASS"
    exit 0
  fi
  sleep 3
done
echo "RESULT: FAIL ($want not live)"; exit 1
