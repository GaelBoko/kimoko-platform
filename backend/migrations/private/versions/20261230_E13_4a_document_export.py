"""E13.4a: the self-contained export of a document (BagIt package), its request and its states.

Revision ID: e13_4a_private_document_export
Revises: e12_4c_private_crypto_shred
Create Date: 2026-12-30

DATABASE_DESIGN.md §10 (`document_export`), API-06, ADR 0093. The table only: the endpoints, the
task that builds the package, the signed link, expiry and revocation are E13.4b.

- `file_role` gains `export_package` (the encrypted ZIP, bucket `working`).
- Type `document_export_state`: `requested -> building -> ready`, `requested | building -> failed`,
  `ready -> expired | revoked`. `failed`, `expired` and `revoked` are terminal.
- `uq_document_export_in_progress`: one export in progress per document and requester (C9).
- `trg_document_export_state` (BEFORE UPDATE): only the transitions above, the request itself never
  changes (`export_transition_invalid`, `export_immutable`: defects of the code).
- `trg_a_document_export_no_delete` (+ `_truncate`): an export is never deleted, the row stays as
  the trace of what left the platform; the package itself is purged from `working`.
- RLS `tenant_isolation` and RESTRICTIVE `document_export_requester` (SELECT) and
  `document_export_requester_update` (UPDATE): the requester only, or a worker (no user set).
- `app_rw`: SELECT, INSERT, and UPDATE of the state columns only.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e13_4a_private_document_export"
down_revision: str | Sequence[str] | None = "e12_4c_private_crypto_shred"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FILE_ROLES_BEFORE = (
    "'block_file', 'archival_rendition', 'import_original', 'import_rendition', 'manifest',"
    " 'ocr_hocr', 'ocr_alto', 'word_positions', 'transcript', 'thumbnail', 'light_copy',"
    " 'consent_proof', 'check_evidence'"
)
_REQUESTER = "(requested_by = app.current_app_user() OR app.current_app_user() IS NULL)"
_STATE_COLUMNS = (
    "state",
    "file_id",
    "package_sha256",
    "size_bytes",
    "error_code",
    "ready_at",
    "expires_at",
    "ended_at",
)
_FROZEN = " OR ".join(
    f"NEW.{c} IS DISTINCT FROM OLD.{c}"
    for c in ("id", "organization_id", "document_id", "requested_by", "requested_at")
)


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    "ALTER TYPE app.file_role ADD VALUE IF NOT EXISTS 'export_package'",
    "CREATE TYPE app.document_export_state AS ENUM"
    " ('requested', 'building', 'ready', 'failed', 'expired', 'revoked')",
    """
    CREATE TABLE app.document_export (
      id               uuid CONSTRAINT pk_document_export PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_document_export_organization_id
                         REFERENCES app.organization (id),
      document_id      uuid NOT NULL,
      requested_by     uuid NOT NULL CONSTRAINT fk_document_export_requested_by
                         REFERENCES app.app_user (id),
      requested_at     timestamptz NOT NULL DEFAULT now(),
      state            app.document_export_state NOT NULL DEFAULT 'requested',
      file_id          uuid CONSTRAINT fk_document_export_file_id REFERENCES app.file_object (id),
      package_sha256   char(64),
      size_bytes       bigint,
      error_code       text,
      ready_at         timestamptz,
      expires_at       timestamptz,
      ended_at         timestamptz,
      CONSTRAINT fk_document_export_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT ck_document_export_sha256
        CHECK (package_sha256 IS NULL OR package_sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_document_export_size CHECK (size_bytes IS NULL OR size_bytes > 0),
      CONSTRAINT ck_document_export_ready
        CHECK (state NOT IN ('ready', 'expired', 'revoked')
               OR (file_id IS NOT NULL AND package_sha256 IS NOT NULL AND size_bytes IS NOT NULL
                   AND ready_at IS NOT NULL AND expires_at IS NOT NULL)),
      CONSTRAINT ck_document_export_failed
        CHECK ((state = 'failed') = (error_code IS NOT NULL)),
      CONSTRAINT ck_document_export_ended
        CHECK ((state IN ('failed', 'expired', 'revoked')) = (ended_at IS NOT NULL))
    )
    """,
    # C9: one export in progress per document and requester.
    "CREATE UNIQUE INDEX uq_document_export_in_progress ON app.document_export"
    " (document_id, requested_by) WHERE state IN ('requested', 'building')",
    "CREATE INDEX ix_document_export_requester ON app.document_export"
    " (organization_id, requested_by, requested_at DESC, id DESC)",
    "CREATE INDEX ix_document_export_document ON app.document_export"
    " (document_id, organization_id) WHERE state = 'ready'",
    "CREATE INDEX ix_document_export_expires_at ON app.document_export (expires_at)"
    " WHERE state = 'ready'",
    f"""
    CREATE FUNCTION app.check_document_export_state() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF {_FROZEN} THEN
        {_raise("export_immutable")}
      END IF;
      IF OLD.state IN ('failed', 'expired', 'revoked') THEN
        {_raise("export_immutable")}
      END IF;
      IF NEW.state IS DISTINCT FROM OLD.state AND NOT (
           (OLD.state = 'requested' AND NEW.state IN ('building', 'failed'))
        OR (OLD.state = 'building' AND NEW.state IN ('ready', 'failed'))
        OR (OLD.state = 'ready' AND NEW.state IN ('expired', 'revoked'))) THEN
        {_raise("export_transition_invalid")}
      END IF;
      -- A ready package never changes: the link points at the bytes that were checked.
      IF OLD.state = 'ready' AND (NEW.file_id IS DISTINCT FROM OLD.file_id
           OR NEW.package_sha256 IS DISTINCT FROM OLD.package_sha256
           OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
           OR NEW.ready_at IS DISTINCT FROM OLD.ready_at
           OR NEW.expires_at IS DISTINCT FROM OLD.expires_at) THEN
        {_raise("export_immutable")}
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_document_export_state BEFORE UPDATE ON app.document_export"
    " FOR EACH ROW EXECUTE FUNCTION app.check_document_export_state()",
    f"""
    CREATE FUNCTION app.refuse_document_export_delete() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      {_raise("export_immutable")}
    END
    $$
    """,
    "CREATE TRIGGER trg_a_document_export_no_delete BEFORE DELETE ON app.document_export"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_document_export_delete()",
    "CREATE TRIGGER trg_a_document_export_no_delete_truncate BEFORE TRUNCATE"
    " ON app.document_export FOR EACH STATEMENT"
    " EXECUTE FUNCTION app.refuse_document_export_delete()",
    # --- RLS and rights (text of `kimoko.core.migrations.enable_tenant_rls`, frozen here) ----
    "ALTER TABLE app.document_export ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.document_export FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.document_export"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    "CREATE POLICY document_export_requester ON app.document_export AS RESTRICTIVE FOR SELECT"
    f" USING {_REQUESTER}",
    "CREATE POLICY document_export_requester_update ON app.document_export AS RESTRICTIVE"
    f" FOR UPDATE USING {_REQUESTER} WITH CHECK {_REQUESTER}",
    "REVOKE ALL ON app.document_export FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.document_export TO app_rw",
    "GRANT UPDATE (" + ", ".join(_STATE_COLUMNS) + ") ON app.document_export TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.document_export",
    "DROP FUNCTION app.refuse_document_export_delete()",
    "DROP FUNCTION app.check_document_export_state()",
    "DROP TYPE app.document_export_state",
    # PostgreSQL cannot drop an enum value: the type is rebuilt without it. A remaining
    # `export_package` file makes the cast fail, loudly: no file is ever deleted to go down.
    "ALTER TYPE app.file_role RENAME TO file_role_e13_4a",
    f"CREATE TYPE app.file_role AS ENUM ({_FILE_ROLES_BEFORE})",
    "ALTER TABLE app.file_object ALTER COLUMN role TYPE app.file_role"
    " USING role::text::app.file_role",
    "DROP TYPE app.file_role_e13_4a",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
