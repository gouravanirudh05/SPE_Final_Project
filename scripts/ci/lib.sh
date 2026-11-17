#!/usr/bin/env bash
# Shared helpers for CI scripts. Sourced, not executed. Never prints secret values.
set -euo pipefail
: "${CI_SECRETS:?CI_SECRETS must point at the per-build temp secrets dir}"
export VAULT_ADDR="${VAULT_ADDR:-http://vault:8200}"

# vault_token: AppRole login (cached per build in CI_SECRETS, re-login when expired).
vault_token() {
  local f="$CI_SECRETS/vault-token"
  if [[ -s "$f" ]] && VAULT_TOKEN="$(cat "$f")" vault token lookup >/dev/null 2>&1; then
    cat "$f"; return
  fi
  : "${VAULT_ROLE_ID:?}" "${VAULT_SECRET_ID:?}"
  install -d -m 700 "$CI_SECRETS"
  ( umask 077
    VAULT_TOKEN='' vault write -field=token auth/approle/login \
      role_id="$VAULT_ROLE_ID" secret_id="$VAULT_SECRET_ID" > "$f" )
  cat "$f"
}

# vault_get <path> <field>  -> value on stdout (pipe it; never echo it)
vault_get() {
  VAULT_TOKEN="$(vault_token)" vault kv get -field="$2" "$1"
}
