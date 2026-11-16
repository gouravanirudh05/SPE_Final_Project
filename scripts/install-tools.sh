#!/usr/bin/env bash
# Install pinned, checksum-verified CLIs into .tools/bin and Python lint/test tools
# into .venv-tools. No root required. Idempotent: already-installed versions are skipped.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/.tools/bin"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$BIN"

# name|version|url|sha256|member-inside-archive ("" = raw binary)
TOOLS=(
  "trivy|0.76.1|https://github.com/aquasecurity/trivy/releases/download/v0.76.1/trivy_0.76.1_Linux-64bit.tar.gz|c7cbe3137fb8a48a17574bede3dd6beb16742d1e9772929940fc90082c39d9c0|trivy"
  "syft|1.56.0|https://github.com/anchore/syft/releases/download/v1.56.0/syft_1.56.0_linux_amd64.tar.gz|1c2493cfcf52d3367d6cb25780d9190c111c2219c34c820574c43e8bae15c528|syft"
  "cosign|3.1.2|https://github.com/sigstore/cosign/releases/download/v3.1.2/cosign-linux-amd64|f7622ed3cf22e55e1ae6377c080979ff77a22da9981c11df222a2e444991e7cf|"
  "kyverno|1.19.2|https://github.com/kyverno/kyverno/releases/download/v1.19.2/kyverno-cli_v1.19.2_linux_x86_64.tar.gz|357eaf1df8bc24ddd5a73979fadeaae6a032e8710f11af264229756e4956bf4a|kyverno"
  "gitleaks|8.30.1|https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz|551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb|gitleaks"
  "vault|2.2.1|https://releases.hashicorp.com/vault/2.2.1/vault_2.2.1_linux_amd64.zip|079435de8ff146bdec4cdbe3be71d672ef4e59e4df6af0f2dba672e71be21a68|vault"
)

for entry in "${TOOLS[@]}"; do
  IFS='|' read -r name version url sha member <<<"$entry"
  stamp="$BIN/.$name-$version"
  if [[ -x "$BIN/$name" && -f "$stamp" ]]; then
    echo "ok      $name $version"
    continue
  fi
  echo "install $name $version"
  file="$TMP/$(basename "$url")"
  curl -fsSL --retry 3 -o "$file" "$url"
  echo "$sha  $file" | sha256sum -c --quiet -
  case "$file" in
    *.tar.gz) tar -xzf "$file" -C "$TMP" "$member"; mv "$TMP/$member" "$BIN/$name" ;;
    *.zip)    unzip -o -q "$file" "$member" -d "$TMP"; mv "$TMP/$member" "$BIN/$name" ;;
    *)        mv "$file" "$BIN/$name" ;;
  esac
  chmod +x "$BIN/$name"
  rm -f "$BIN/.$name-"*
  touch "$stamp"
done

# Python tooling (pinned) via uv
VENV="$ROOT/.venv-tools"
if [[ ! -x "$VENV/bin/python" ]]; then
  uv venv --python 3.12 "$VENV"
fi
extra=()
[[ -f "$ROOT/app/requirements-dev.txt" ]] && extra+=(-r "$ROOT/app/requirements-dev.txt")
[[ -f "$ROOT/tools/pyproject.toml" ]] && extra+=(-e "$ROOT/tools[dev]")
uv pip install --quiet --python "$VENV/bin/python" \
  ruff==0.17.3 yamllint==1.38.0 ansible-lint==26.10.1 shellcheck-py==0.11.0.1 \
  pytest==9.1.1 ansible-core==2.21.6 kubernetes==37.0.1 hvac==2.4.0 requests==2.34.2 \
  "${extra[@]}"

# Ansible collections (pinned in ansible/requirements.yml)
"$VENV/bin/ansible-galaxy" collection install -r "$ROOT/ansible/requirements.yml" \
  -p "$ROOT/ansible/collections" >/dev/null
echo "Ansible collections ready"
echo "Python tools ready in $VENV"
