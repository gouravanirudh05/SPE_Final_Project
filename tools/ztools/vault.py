"""Vault AppRole login and KV v2 reads. Secrets are returned, never logged."""

from __future__ import annotations

import os
from pathlib import Path

import hvac


def read_secret(path: str, field: str) -> str:
    """Login with the AppRole whose ids are mounted as files, then read secret/<path>.<field>."""
    client = hvac.Client(url=os.environ.get("VAULT_ADDR", "http://vault:8200"))
    role_id = Path(os.environ.get("VAULT_ROLE_ID_FILE", "/run/secrets/vault-role-id")).read_text()
    secret_id = Path(
        os.environ.get("VAULT_SECRET_ID_FILE", "/run/secrets/vault-secret-id")
    ).read_text()
    client.auth.approle.login(role_id=role_id.strip(), secret_id=secret_id.strip())
    data = client.secrets.kv.v2.read_secret_version(
        path=path, mount_point="secret", raise_on_deleted_version=True
    )
    return data["data"]["data"][field]
