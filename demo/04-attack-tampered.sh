#!/usr/bin/env bash
# Attack C: a tag that pointed at a signed image is overwritten with a different image;
# the victim deploys BY TAG. The new digest has no signature.
source "$(dirname "$0")/lib.sh"
say "Attack C: tampered tag (overwrite after signing, deploy by tag)"
legit=$(current_ref)
docker pull -q "$legit" >/dev/null
docker tag "$legit" "$REPO:release"
push_ref "$REPO:release" >/dev/null
echo "step 1: tag :release -> legitimate signed digest ${legit#*@}"
echo "        server-side dry run (would it be admitted?):"
pod_yaml attack-tampered "$REPO:release" | k create --dry-run=server -f - 2>&1 | sed 's/^/        /'
printf 'FROM %s\nLABEL zt.attack=tampered\nRUN ["python","-c","open(\\"/tmp/x\\",\\"w\\").write(\\"backdoor\\")"]\n' "$legit" \
  | docker build -q -t "$REPO:release" - >/dev/null
new=$(push_ref "$REPO:release")
echo "step 2: attacker overwrote :release -> ${new#*@}"
attempt tampered attack-tampered "$REPO:release"
