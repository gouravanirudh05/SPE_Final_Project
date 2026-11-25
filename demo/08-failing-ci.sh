#!/usr/bin/env bash
# Negative test (P11.6): a remediation PR whose CI fails must never be merged.
# Opens the PR with auto-merge off, pushes a failing test onto its branch, then turns auto-merge on.
source "$(dirname "$0")/lib.sh"
R="$GITHUB_OWNER/$GITHUB_REPO"; wt=$(mktemp -d)
cleanup() { git -C "$ROOT" worktree remove --force "$wt" 2>/dev/null || true; }
trap cleanup EXIT
"$ROOT/simulation/automerge.sh" off
"$ROOT/simulation/simulate-cve.sh"
n=""
for _ in $(seq 60); do
  n=$(gh pr list -R "$R" --state open --json number,headRefName --jq '[.[]|select(.headRefName|startswith("autofix/"))][0].number // empty')
  [[ -n "$n" ]] && break
  sleep 5
done
[[ -n "$n" ]] || { echo "no PR"; exit 1; }
b=$(gh pr view "$n" -R "$R" --json headRefName --jq .headRefName)
git -C "$ROOT" fetch -q origin "$b"
git -C "$ROOT" worktree add -q --detach "$wt" FETCH_HEAD
printf '\n\ndef test_injected_failure():\n    raise AssertionError("P11 negative test")\n' >> "$wt/app/tests/test_app.py"
git -C "$wt" commit -q -am "test(p11): inject failing test into remediation PR"
git -C "$wt" push -q origin "HEAD:refs/heads/$b"
echo "PR #$n now has a failing test; enabling auto-merge"
"$ROOT/simulation/automerge.sh" on
for _ in $(seq 120); do
  gh pr view "$n" -R "$R" --json labels --jq '.labels[].name' | grep -q needs-human && break
  sleep 5
done
sleep 70 # several more patcher iterations: must not merge or comment again
gh pr view "$n" -R "$R" --json state,labels,comments --jq '{state, labels: [.labels[].name], comments: (.comments|length)}'
gh pr checks "$n" -R "$R" || true
[[ "$(gh pr view "$n" -R "$R" --json state,labels,comments --jq '.state + " " + ([.labels[].name]|index("needs-human")!=null|tostring) + " " + (.comments|length|tostring)')" == "OPEN true 1" ]] &&
  echo "RESULT: PASS (not merged, needs-human, one comment)"
