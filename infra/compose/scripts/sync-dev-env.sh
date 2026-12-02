#!/usr/bin/env bash
# Keep a local infra/compose/.env usable across versions: append every variable of .env.example
# that .env does not define yet, with its example (fake) value. Existing values are never changed
# or removed. Prints the names added, never the values. Development only (DEP-20).
set -euo pipefail

compose_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
example="$compose_dir/.env.example"
env_file="$compose_dir/.env"

if [[ ! -f "$env_file" ]]; then
  cp "$example" "$env_file"
  exit 0
fi

defined="$(sed -n 's/^\([A-Z][A-Z0-9_]*\)=.*/\1/p' "$env_file" | tr -d '\r')"
added=()
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%$'\r'}"
  [[ "$line" =~ ^([A-Z][A-Z0-9_]*)= ]] || continue
  name="${BASH_REMATCH[1]}"
  if ! grep -qxF "$name" <<<"$defined"; then
    if [[ ${#added[@]} -eq 0 ]]; then
      printf '\n# Added by make env from .env.example on %s\n' "$(date -u +%Y-%m-%d)" >>"$env_file"
    fi
    printf '%s\n' "$line" >>"$env_file"
    added+=("$name")
  fi
done <"$example"

if [[ ${#added[@]} -gt 0 ]]; then
  echo "infra/compose/.env: added ${added[*]}"
fi
