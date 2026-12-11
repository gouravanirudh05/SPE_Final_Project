#!/usr/bin/env bash
# Idempotent Vault seeding (Handout P5). Safe to run repeatedly; re-seeds a wiped dev Vault.
#   - KV v2 at secret/
#   - secret/zt/{dockerhub,github-jenkins,github-patcher,cosign}
#   - Cosign key pair generated ONCE (encrypted seed kept in git-ignored .secrets/),
#     public key written to security/cosign.pub
#   - AppRoles jenkins + patcher with least-privilege policies and STABLE custom
#     role_id/secret_id (stored in .secrets/) so consumers survive Vault restarts.
# Flags: --rotate  regenerate the Cosign key pair and AppRole secret_ids.
# Prints "CHANGED: <what>" for every mutation (Ansible uses this for changed_when).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SECRETS="$ROOT/.secrets"
export PATH="$ROOT/.tools/bin:$PATH"
export VAULT_ADDR="${VAULT_ADDR:-http://127.0.0.1:8200}"
ROTATE=false
[[ "${1:-}" == "--rotate" ]] && ROTATE=true

set -a
# shellcheck disable=SC1091
source "$ROOT/.env"
set +a
: "${VAULT_DEV_ROOT_TOKEN:?}" "${DOCKERHUB_USER:?}" "${DOCKERHUB_TOKEN:?}"
: "${GITHUB_PAT_JENKINS:?}" "${GITHUB_PAT_PATCHER:?}"
export VAULT_TOKEN="$VAULT_DEV_ROOT_TOKEN"
umask 077
mkdir -p "$SECRETS"

changed() { echo "CHANGED: $*"; }

for _ in $(seq 30); do vault status >/dev/null 2>&1 && break; sleep 2; done
vault status >/dev/null

# ---- KV v2 at secret/ ----
if ! vault secrets list -format=json | jq -e '."secret/".options.version == "2"' >/dev/null; then
  vault secrets enable -path=secret -version=2 kv >/dev/null
  changed "enabled kv-v2 at secret/"
fi

# kv_put PATH k=v...  — writes only if the stored data differs (no new version otherwise).
kv_put() {
  local path="$1"; shift
  local want current
  want=$(jq -cn --args '[$ARGS.positional[] | index("=") as $i | {(.[:$i]): .[$i+1:]}] | add' "$@")
  current=$(vault kv get -format=json "$path" 2>/dev/null | jq -c '.data.data' || echo null)
  if [[ "$(jq -S . <<<"$want")" != "$(jq -S . <<<"$current")" ]]; then
    vault kv put "$path" "$@" >/dev/null
    changed "wrote $path"
  fi
}

kv_put secret/zt/dockerhub      "username=$DOCKERHUB_USER" "token=$DOCKERHUB_TOKEN"
kv_put secret/zt/github-jenkins "token=$GITHUB_PAT_JENKINS"
kv_put secret/zt/github-patcher "token=$GITHUB_PAT_PATCHER"

# ---- Cosign key pair (generated once; encrypted key + password are the seed) ----
KEY_SEED="$SECRETS/cosign.key"
PW_SEED="$SECRETS/cosign.password"
if $ROTATE || [[ ! -s "$KEY_SEED" || ! -s "$PW_SEED" ]]; then
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  openssl rand -hex 32 > "$tmp/pw"
  (cd "$tmp" && COSIGN_PASSWORD="$(cat pw)" cosign generate-key-pair >/dev/null 2>&1)
  install -m 600 "$tmp/cosign.key" "$KEY_SEED"
  install -m 600 "$tmp/pw" "$PW_SEED"
  install -m 644 "$tmp/cosign.pub" "$ROOT/security/cosign.pub"
  shred -u "$tmp/cosign.key" "$tmp/pw" 2>/dev/null || true
  changed "generated cosign key pair (public key -> security/cosign.pub)"
fi
# Public key must always match the seed (re-derive; never trust a stale file).
pub=$(COSIGN_PASSWORD="$(cat "$PW_SEED")" cosign public-key --key "$KEY_SEED" 2>/dev/null)
if [[ "$pub" != "$(cat "$ROOT/security/cosign.pub" 2>/dev/null)" ]]; then
  printf '%s\n' "$pub" > "$ROOT/security/cosign.pub"; chmod 644 "$ROOT/security/cosign.pub"
  changed "refreshed security/cosign.pub from key seed"
fi
kv_put secret/zt/cosign "private_key=$(cat "$KEY_SEED")" "password=$(cat "$PW_SEED")"

# ---- AppRole auth, policies, roles ----
if ! vault auth list -format=json | jq -e '."approle/"' >/dev/null; then
  vault auth enable approle >/dev/null
  changed "enabled approle auth"
fi

# Audit device: every request is logged (secret values HMAC-hashed, never in clear) to a file
# that Logstash ships to ELK as `secret_access` events. mode=0644 so Logstash (uid 1000) can read.
if ! vault audit list -format=json 2>/dev/null | jq -e '."file/"' >/dev/null; then
  vault audit enable file file_path=/vault/logs/audit.log mode=0644 >/dev/null
  changed "enabled file audit device"
fi

for role in jenkins patcher; do
  policy_file="$ROOT/compose/vault/policies/$role.hcl"
  if [[ "$(vault policy read "$role" 2>/dev/null || true)" != "$(cat "$policy_file")" ]]; then
    vault policy write "$role" "$policy_file" >/dev/null
    changed "policy $role"
  fi

  want_cfg=$(jq -cn --arg p "$role" '{token_policies:[$p], token_ttl:900, token_max_ttl:1800, secret_id_ttl:0, secret_id_num_uses:0, token_type:"service"}')
  have_cfg=$(vault read -format=json "auth/approle/role/$role" 2>/dev/null \
    | jq -c '.data | {token_policies, token_ttl, token_max_ttl, secret_id_ttl, secret_id_num_uses, token_type}' || echo null)
  if [[ "$(jq -S . <<<"$want_cfg")" != "$(jq -S . <<<"$have_cfg")" ]]; then
    vault write "auth/approle/role/$role" token_policies="$role" token_ttl=15m token_max_ttl=30m \
      secret_id_ttl=0 secret_id_num_uses=0 token_type=service >/dev/null
    changed "approle role $role"
  fi

  # Stable, locally generated IDs (custom role_id / custom-secret-id).
  rid_file="$SECRETS/vault-$role-role-id"; sid_file="$SECRETS/vault-$role-secret-id"
  [[ -s "$rid_file" ]] || { uuidgen > "$rid_file"; changed "new role_id seed for $role"; }
  if $ROTATE || [[ ! -s "$sid_file" ]]; then uuidgen > "$sid_file"; changed "new secret_id seed for $role"; fi
  rid=$(cat "$rid_file"); sid=$(cat "$sid_file")

  if [[ "$(vault read -field=role_id "auth/approle/role/$role/role-id")" != "$rid" ]]; then
    vault write "auth/approle/role/$role/role-id" role_id="$rid" >/dev/null
    changed "set role_id for $role"
  fi
  if ! VAULT_TOKEN='' vault write -field=token auth/approle/login role_id="$rid" secret_id="$sid" >/dev/null 2>&1; then
    vault write -f "auth/approle/role/$role/custom-secret-id" secret_id="$sid" >/dev/null
    changed "set secret_id for $role"
  fi
done

# JCasC (hashicorp-vault-plugin) reads checkout credentials from Vault with the jenkins AppRole.
casc="$SECRETS/jenkins-casc-vault.properties"
want_casc=$(printf '%s\n' \
  "CASC_VAULT_URL=http://vault:8200" \
  "CASC_VAULT_APPROLE=$(cat "$SECRETS/vault-jenkins-role-id")" \
  "CASC_VAULT_APPROLE_SECRET=$(cat "$SECRETS/vault-jenkins-secret-id")" \
  "CASC_VAULT_PATHS=secret/zt/github-jenkins" \
  "CASC_VAULT_ENGINE_VERSION=2")
if [[ "$want_casc" != "$(cat "$casc" 2>/dev/null)" ]]; then
  printf '%s\n' "$want_casc" > "$casc"
  changed "wrote jenkins-casc-vault.properties"
fi

echo "vault bootstrap complete"
