#!/bin/bash
# Keycloak entrypoint: Keycloak reads no `*_FILE` variable, so the mounted secrets (DEP-07)
# are exported here before starting. The realm import resolves ${...} placeholders from the
# environment (secrets are never written in infra/keycloak/realm-kimoko.json).
set -euo pipefail

read_secret() { tr -d '\r\n' < "/run/secrets/$1"; }

export KC_DB_PASSWORD="$(read_secret keycloak_database_password)"
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(read_secret keycloak_bootstrap_admin_password)"
export KIMOKO_KEYCLOAK_ADMIN_CLIENT_SECRET="$(read_secret keycloak_admin_client_secret)"

exec /opt/keycloak/bin/kc.sh "$@"
