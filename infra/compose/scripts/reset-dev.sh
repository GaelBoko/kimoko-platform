#!/usr/bin/env bash
# Destroy the development volumes and local secrets, then nothing else.
# DEP-19: refused unless KIMOKO_ENVIRONMENT is exactly "dev".
# The environment variable wins over infra/compose/.env; with neither, the script refuses.
# Option --check: only verify the environment (used by tests), destroy nothing.
set -euo pipefail

compose_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="$compose_dir/.env"

environment="${KIMOKO_ENVIRONMENT:-}"
if [[ -z "$environment" && -f "$env_file" ]]; then
  environment="$(grep -E '^KIMOKO_ENVIRONMENT=' "$env_file" | tail -n 1 | cut -d= -f2- | tr -d "\r\"' ")"
fi

if [[ "$environment" != "dev" ]]; then
  echo "reset-dev refusé : KIMOKO_ENVIRONMENT='${environment:-<absent>}' (seul 'dev' est accepté, DEP-19)." >&2
  exit 1
fi

if [[ "${1:-}" == "--check" ]]; then
  echo "reset-dev : environnement dev confirmé."
  exit 0
fi

docker compose --project-directory "$compose_dir" -f "$compose_dir/docker-compose.yml" \
  down --volumes --remove-orphans
rm -rf "$compose_dir/secrets"
echo "Stack de développement réinitialisée. Relancer : make dev && make migrate && make seed"
