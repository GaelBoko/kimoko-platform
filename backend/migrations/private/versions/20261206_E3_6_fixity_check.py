"""E3.6: `fixity_check`, the append-only record of integrity checks of stored objects.

One row per check of one copy of one file (DATABASE_DESIGN.md §13.4, DB-06). Never updated or
deleted, the owner included (`app.refuse_append_only`, DB-24). RLS: the organisation's own rows.
`app_rw` reads and inserts.

Revision ID: e3_6_private_fixity_check
Revises: e3_3_private_upload
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e3_6_private_fixity_check"
down_revision: str | Sequence[str] | None = "e3_3_private_upload"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE app.fixity_check (
      id               uuid CONSTRAINT pk_fixity_check PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_fixity_check_organization_id
                         REFERENCES app.organization (id),
      file_object_id   uuid NOT NULL CONSTRAINT fk_fixity_check_file_object_id
                         REFERENCES app.file_object (id),
      copy_location    text NOT NULL,
      checked_at       timestamptz NOT NULL DEFAULT now(),
      outcome          text NOT NULL,
      observed_sha256  char(64),
      CONSTRAINT ck_fixity_check_copy CHECK (copy_location IN ('primary', 'replica', 'offsite')),
      CONSTRAINT ck_fixity_check_outcome
        CHECK (outcome IN ('ok', 'mismatch', 'missing', 'unreadable', 'error')),
      CONSTRAINT ck_fixity_check_observed CHECK (
        observed_sha256 IS NULL OR observed_sha256 ~ '^[0-9a-f]{64}$')
    )
    """,
    "CREATE INDEX ix_fixity_file_last ON app.fixity_check"
    " (organization_id, file_object_id, checked_at DESC)",
    "CREATE INDEX ix_fixity_failures ON app.fixity_check (organization_id, checked_at)"
    " WHERE outcome <> 'ok'",
    "CREATE INDEX ix_fixity_check_file_object_id ON app.fixity_check (file_object_id)",
    "CREATE TRIGGER trg_a_append_only BEFORE UPDATE OR DELETE ON app.fixity_check"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_append_only()",
    "CREATE TRIGGER trg_a_append_only_truncate BEFORE TRUNCATE ON app.fixity_check"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_append_only()",
    "ALTER TABLE app.fixity_check ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.fixity_check FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.fixity_check"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    "REVOKE ALL ON app.fixity_check FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.fixity_check TO app_rw",
)

DOWNGRADE = ("DROP TABLE app.fixity_check",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
