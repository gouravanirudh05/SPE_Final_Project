#!/usr/bin/env bash
# SPDX SBOM of the local image with Syft.
set -euo pipefail
: "${IMAGE_REPO:?}" "${SHORT_SHA:?}"
syft -q "docker:$IMAGE_REPO:$SHORT_SHA" -o spdx-json=sbom.spdx.json
echo "SBOM: $(jq '.packages | length' sbom.spdx.json) packages -> sbom.spdx.json"
