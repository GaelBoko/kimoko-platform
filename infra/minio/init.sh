#!/usr/bin/env bash
# MinIO initialisation, idempotent (DEPLOYMENT.md §9 step 4, §11.1).
# - four buckets; Object Lock + versioning on the archive bucket, default GOVERNANCE retention
#   of 100 years as a safety net (DEP-11: the service also sets the retention on each object);
# - one service account per access profile, each with its own policy (policies/*.json);
# - check: an object locked in the archive bucket cannot be deleted by svc-private.
set -euo pipefail

: "${KIMOKO_STORAGE_BUCKET_WORKING:?}" "${KIMOKO_STORAGE_BUCKET_ARCHIVE:?}"
: "${KIMOKO_STORAGE_BUCKET_DERIVATIVES:?}" "${KIMOKO_STORAGE_BUCKET_PUBLIC:?}"

secret() { tr -d '\r\n' < "/run/secrets/$1"; }
policies_dir="$(dirname "${BASH_SOURCE[0]}")/policies"
export MC_CONFIG_DIR="$(mktemp -d)"
endpoint="${MINIO_ENDPOINT:-http://minio:9000}"

mc alias set local "$endpoint" "$(secret minio_root_user)" "$(secret minio_root_password)" >/dev/null

# --- Buckets ---------------------------------------------------------------
mc mb --ignore-existing --with-lock "local/$KIMOKO_STORAGE_BUCKET_ARCHIVE"
mc retention set --default GOVERNANCE 36500d "local/$KIMOKO_STORAGE_BUCKET_ARCHIVE" >/dev/null
for bucket in "$KIMOKO_STORAGE_BUCKET_WORKING" "$KIMOKO_STORAGE_BUCKET_DERIVATIVES" \
              "$KIMOKO_STORAGE_BUCKET_PUBLIC"; do
  mc mb --ignore-existing "local/$bucket"
  mc anonymous set none "local/$bucket" >/dev/null   # DEP-12: no anonymous access
done
mc anonymous set none "local/$KIMOKO_STORAGE_BUCKET_ARCHIVE" >/dev/null

# --- Service accounts and policies ------------------------------------------
render_policy() { # replace bucket placeholders in a policy template
  sed -e "s/@WORKING@/$KIMOKO_STORAGE_BUCKET_WORKING/g" \
      -e "s/@ARCHIVE@/$KIMOKO_STORAGE_BUCKET_ARCHIVE/g" \
      -e "s/@DERIVATIVES@/$KIMOKO_STORAGE_BUCKET_DERIVATIVES/g" \
      -e "s/@PUBLIC@/$KIMOKO_STORAGE_BUCKET_PUBLIC/g" \
      -e "s/@ARCHIVE_REPLICA@/${KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA:-}/g" "$1"
}

account() { # account POLICY_NAME ACCESS_KEY_SECRET SECRET_KEY_SECRET
  local policy="$1" access secret_key rendered
  access="$(secret "$2")"
  secret_key="$(secret "$3")"
  rendered="$(mktemp)"
  render_policy "$policies_dir/$policy.json" > "$rendered"
  mc admin policy create local "$policy" "$rendered" >/dev/null
  mc admin user add local "$access" "$secret_key" >/dev/null
  mc admin policy attach local "$policy" --user "$access" >/dev/null 2>&1 || true
  rm -f "$rendered"
  echo "compte de service prêt : $policy"
}

account svc-private s3_private_access_key s3_private_secret_key
account svc-public-writer s3_public_writer_access_key s3_public_writer_secret_key
account svc-public-reader s3_public_reader_access_key s3_public_reader_secret_key
# The only account allowed to bypass the retention, for storage.orphan_sweep (ADR 0028).
account svc-orphan-sweeper s3_orphan_sweeper_access_key s3_orphan_sweeper_secret_key
# Read-only reader of the archive replica, for storage.fixity_sweep (ADR 0092). Only when a
# replica bucket is named (E13.3 sets up the replication; MINIO_ENDPOINT must then be the MinIO
# holding the replica). svc-private gets no right on it.
if [[ -n "${KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA:-}" ]]; then
  account svc-fixity-reader s3_fixity_reader_access_key s3_fixity_reader_secret_key
fi

# --- Check: a locked archive object cannot be deleted by svc-private --------
# The probe is written once and stays locked (no bypass anywhere); each run re-checks it.
mc alias set private "$endpoint" "$(secret s3_private_access_key)" \
  "$(secret s3_private_secret_key)" >/dev/null
probe="private/$KIMOKO_STORAGE_BUCKET_ARCHIVE/_init-check/object-lock-probe"
if ! mc stat "$probe" >/dev/null 2>&1; then
  echo "object-lock probe" | mc pipe "$probe" >/dev/null
fi
version="$(mc stat --json "$probe" | sed -n 's/.*"versionID":"\([^"]*\)".*/\1/p')"
if [[ -z "$version" ]]; then
  echo "ÉCHEC : la sonde de l'archive n'est pas versionnée (Object Lock absent ?)" >&2
  exit 1
fi
if mc rm --version-id "$version" "$probe" >/dev/null 2>&1; then
  echo "ÉCHEC : svc-private a pu supprimer un objet verrouillé de l'archive (INV-1)" >&2
  exit 1
fi
echo "Object Lock vérifié : suppression refusée à svc-private."
echo "MinIO initialisé."
