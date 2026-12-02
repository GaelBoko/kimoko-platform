#!/bin/bash
# DEVELOPMENT ONLY (DEP-20): one test account per role in the `kimoko` realm, idempotent.
# Run by the `keycloak-dev-users` service of infra/compose/docker-compose.yml, never in
# staging or production. The password is documented in infra/compose/README.md.
# Roles are not stored in Keycloak (CLAUDE.md §10.1): the accounts are mapped to roles in the
# application database by `kimoko seed-dev` (E1).
set -euo pipefail

if [[ "${KIMOKO_ENVIRONMENT:-}" != "dev" ]]; then
  echo "create-dev-users.sh refusé : KIMOKO_ENVIRONMENT='${KIMOKO_ENVIRONMENT:-}' (DEP-20)" >&2
  exit 1
fi

kcadm=/opt/keycloak/bin/kcadm.sh
export HOME="$(mktemp -d)"
"$kcadm" config credentials --server "${KEYCLOAK_URL:-http://keycloak:8080}" --realm master \
  --user "${KC_BOOTSTRAP_ADMIN_USERNAME:-admin}" \
  --password "$(tr -d '\r\n' < /run/secrets/keycloak_bootstrap_admin_password)" >/dev/null

# No mail relay in development: e-mail verification is disabled in the dev realm only.
"$kcadm" update realms/kimoko -s verifyEmail=false

password="${KIMOKO_DEV_USERS_PASSWORD:-kimoko-dev-password}"
for account in visitor author guest archivist admin supervisor operator; do
  email="${account}@dev.local"
  if [[ -z "$("$kcadm" get users -r kimoko -q "email=$email" -q exact=true --fields id --format csv --noquotes)" ]]; then
    "$kcadm" create users -r kimoko -s "username=$email" -s "email=$email" \
      -s emailVerified=true -s enabled=true -s "firstName=$account" -s lastName=Dev >/dev/null
    "$kcadm" set-password -r kimoko --username "$email" --new-password "$password"
    echo "compte de développement créé : $email"
  fi
done

# DEP-14: the accounts aimed at a sensitive role (SEC-01) must present a second factor at login.
# In the application, E1.5 adds a member to this group when it grants a sensitive role.
group_id="$("$kcadm" get groups -r kimoko -q search=mfa-required -q exact=true --fields id --format csv --noquotes)"
for account in archivist admin supervisor operator; do
  user_id="$("$kcadm" get users -r kimoko -q "email=${account}@dev.local" -q exact=true --fields id --format csv --noquotes)"
  membership="users/$user_id/groups/$group_id"
  "$kcadm" update "$membership" -r kimoko -s realm=kimoko -s "userId=$user_id" -s "groupId=$group_id" -n
done
