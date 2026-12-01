#!/bin/sh
# DEVELOPMENT ONLY: OpenBao runs in `-dev` mode (in memory, unsealed). Enable the transit
# engine used by the KeyProvider (SEC-05). Production uses config.hcl, the Shamir 2-of-3
# ceremony and docs/runbooks/descellement-openbao.md (DEPLOYMENT.md §13.2).
set -eu

export BAO_ADDR="${BAO_ADDR:-http://openbao:8200}"
BAO_TOKEN="$(tr -d '\r\n' < /run/secrets/openbao_token)"
export BAO_TOKEN

if ! bao secrets list -format=json | grep -q '"transit/"'; then
  bao secrets enable transit
fi
echo "OpenBao (dev) : moteur transit prêt."
