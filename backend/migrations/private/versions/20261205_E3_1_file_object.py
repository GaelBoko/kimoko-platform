"""E3.1: file types and `app.file_object` (DATABASE_DESIGN.md §7, DB-06, DB-07).

`file_object` rows are written once. Only `scan_state` (verification result, final once left
`pending`/`scanning`) and `format_details` (enriched by ingestion) are updatable by `app_rw`; there
is no DELETE (a draft file stays in `working` until the purge, §13.6). Every other column is
protected by column-level grants.

Added to the reference DDL: named constraints, `fk_file_object_created_by`, `ck_file_object_sha256`
(lowercase hex), `ck_file_object_key` (relative, no `..`, no leading slash),
`ck_file_object_details` (JSON object) and `trg_file_object_scan_state`.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e3_1_private_file_object"
down_revision: str | Sequence[str] | None = "e2_6_private_notification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TYPE app.file_role AS ENUM ('block_file', 'archival_rendition', 'import_original',
      'import_rendition', 'manifest', 'ocr_hocr', 'ocr_alto', 'word_positions', 'transcript',
      'thumbnail', 'light_copy', 'consent_proof', 'check_evidence')
    """,
    "CREATE TYPE app.storage_bucket AS ENUM ('working', 'archive', 'derivatives')",
    """
    CREATE TYPE app.scan_state AS ENUM ('pending', 'scanning', 'clean', 'infected',
      'hash_mismatch', 'rejected_type')
    """,
    """
    CREATE TABLE app.file_object (
      id               uuid PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_file_object_organization_id
                         REFERENCES app.organization (id),
      bucket           app.storage_bucket NOT NULL,
      object_key       text NOT NULL,
      role             app.file_role NOT NULL,
      media_type       text NOT NULL,
      size_bytes       bigint NOT NULL,
      sha256           char(64) NOT NULL,
      encryption       text NOT NULL DEFAULT 'org_dek',
      scan_state       app.scan_state NOT NULL DEFAULT 'pending',
      format_details   jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at       timestamptz NOT NULL DEFAULT now(),
      created_by       uuid CONSTRAINT fk_file_object_created_by REFERENCES app.app_user (id),
      CONSTRAINT uq_file_object_key UNIQUE (organization_id, bucket, object_key),
      CONSTRAINT ck_file_object_size CHECK (size_bytes >= 0),
      CONSTRAINT ck_file_object_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_file_object_encryption CHECK (encryption IN ('org_dek', 'page_dek', 'none')),
      CONSTRAINT ck_file_object_archive_encryption
        CHECK (bucket <> 'archive' OR encryption = 'page_dek'),
      CONSTRAINT ck_file_object_key
        CHECK (object_key <> '' AND object_key !~ '^/' AND object_key !~ '(^|/)[.][.](/|$)'),
      CONSTRAINT ck_file_object_details CHECK (jsonb_typeof(format_details) = 'object')
    )
    """,
    "CREATE INDEX ix_file_object_org_sha ON app.file_object (organization_id, sha256)",
    "ALTER TABLE app.file_object ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.file_object FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.file_object"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    """
    CREATE FUNCTION app.check_file_scan_transition() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF NEW.scan_state IS DISTINCT FROM OLD.scan_state AND (
           OLD.scan_state NOT IN ('pending', 'scanning')
           OR NEW.scan_state = 'pending'
           OR (OLD.scan_state = 'scanning' AND NEW.scan_state = 'scanning')
         ) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'file_scan_state_final';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_file_object_scan_state BEFORE UPDATE ON app.file_object"
    " FOR EACH ROW EXECUTE FUNCTION app.check_file_scan_transition()",
    "REVOKE ALL ON app.file_object FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.file_object TO app_rw",
    "GRANT UPDATE (scan_state, format_details) ON app.file_object TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.file_object",
    "DROP FUNCTION app.check_file_scan_transition()",
    "DROP TYPE app.scan_state",
    "DROP TYPE app.storage_bucket",
    "DROP TYPE app.file_role",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
