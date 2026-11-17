#!/usr/bin/env bash
# Push IMAGE_REPO:SHORT_SHA and write the immutable reference repo@sha256:... to image-ref.txt.
set -euo pipefail
: "${IMAGE_REPO:?}" "${SHORT_SHA:?}"
docker push "$IMAGE_REPO:$SHORT_SHA" | tee push.log
digest=$(grep -oE 'digest: sha256:[0-9a-f]{64}' push.log | tail -1 | cut -d' ' -f2)
[[ -n "$digest" ]] || { echo "could not determine pushed digest"; exit 1; }
echo "$IMAGE_REPO@$digest" > image-ref.txt
echo "pushed: $(cat image-ref.txt)"
