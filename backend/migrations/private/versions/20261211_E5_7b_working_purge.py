"""E5.7b purge of `working`: `file_object.purged_at`.

Revision ID: e5_7b_private_working_purge
Revises: e5_5_private_immutability
Create Date: 2026-12-11

DATABASE_DESIGN.md §7; ADR 0038. The record is never deleted, only the object: `purged_at` says
it is gone. It is cleared when the same content is stored again.

- `ck_file_object_purged`: only an object of `working` is ever purged.
- `trg_file_object_purge`: a file that a block, a page or a consent points at is never purged.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e5_7b_private_working_purge"
down_revision: str | Sequence[str] | None = "e5_5_private_immutability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE app.file_object ADD COLUMN purged_at timestamptz",
    "ALTER TABLE app.file_object ADD CONSTRAINT ck_file_object_purged"
    " CHECK (purged_at IS NULL OR bucket = 'working')",
    "CREATE INDEX ix_file_object_purgeable ON app.file_object (organization_id, id)"
    " WHERE bucket = 'working' AND purged_at IS NULL",
    """
    CREATE FUNCTION app.check_file_purge() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF EXISTS (SELECT 1 FROM app.block WHERE file_id = NEW.id)
         OR EXISTS (SELECT 1 FROM app.page WHERE archival_file_id = NEW.id)
         OR EXISTS (SELECT 1 FROM app.consent WHERE proof_file_id = NEW.id) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'file_in_use';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_file_object_purge BEFORE UPDATE OF purged_at ON app.file_object"
    " FOR EACH ROW WHEN (NEW.purged_at IS NOT NULL)"
    " EXECUTE FUNCTION app.check_file_purge()",
    "GRANT UPDATE (purged_at) ON app.file_object TO app_rw",
)

DOWNGRADE = (
    "DROP TRIGGER trg_file_object_purge ON app.file_object",
    "DROP FUNCTION app.check_file_purge()",
    "DROP INDEX app.ix_file_object_purgeable",
    "ALTER TABLE app.file_object DROP CONSTRAINT ck_file_object_purged",
    "ALTER TABLE app.file_object DROP COLUMN purged_at",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
