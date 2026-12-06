"""E3.3a: `app.organization_key` and `app.upload` (DATABASE_DESIGN.md §7, DB-09, ADR 0021, H-32).

`organization_key`: the organisation's wrapped data key, written once (no UPDATE, no DELETE).
`upload`: one row per multipart upload; `scan_state` (added to the reference DDL, ADR 0021) follows
the rules of `file_object.scan_state` (same trigger function) and a row is visible to its creator
only (RESTRICTIVE policy). Only the completion columns are updatable by `app_rw`.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e3_3_private_upload"
down_revision: str | Sequence[str] | None = "e3_1_private_file_object"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CREATOR = "(created_by = app.current_app_user() OR app.current_app_user() IS NULL)"

UPGRADE = (
    """
    CREATE TABLE app.organization_key (
      organization_id  uuid PRIMARY KEY CONSTRAINT fk_organization_key_organization_id
                         REFERENCES app.organization (id),
      kek_ref          text NOT NULL,
      wrapped_dek      bytea NOT NULL,
      created_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT ck_organization_key_wrapped CHECK (octet_length(wrapped_dek) > 0)
    )
    """,
    "ALTER TABLE app.organization_key ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.organization_key FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.organization_key"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    "REVOKE ALL ON app.organization_key FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.organization_key TO app_rw",
    """
    CREATE TABLE app.upload (
      id                    uuid PRIMARY KEY,
      organization_id       uuid NOT NULL CONSTRAINT fk_upload_organization_id
                              REFERENCES app.organization (id),
      purpose               text NOT NULL,
      filename              text NOT NULL,
      announced_media_type  text NOT NULL,
      announced_size        bigint NOT NULL,
      announced_sha256      char(64) NOT NULL,
      s3_upload_id          text NOT NULL,
      working_key           text NOT NULL,
      part_size             integer NOT NULL,
      file_id               uuid CONSTRAINT fk_upload_file_id REFERENCES app.file_object (id),
      scan_state            app.scan_state NOT NULL DEFAULT 'pending',
      completed_at          timestamptz,
      expires_at            timestamptz NOT NULL,
      created_at            timestamptz NOT NULL DEFAULT now(),
      created_by            uuid NOT NULL CONSTRAINT fk_upload_created_by
                              REFERENCES app.app_user (id),
      CONSTRAINT ck_upload_purpose CHECK (purpose IN ('block_file', 'import', 'consent_proof')),
      CONSTRAINT ck_upload_size CHECK (announced_size > 0),
      CONSTRAINT ck_upload_part_size CHECK (part_size >= 5242880),
      CONSTRAINT ck_upload_sha256 CHECK (announced_sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_upload_working_key
        CHECK (working_key <> '' AND working_key !~ '^/' AND working_key !~ '(^|/)[.][.](/|$)'),
      CONSTRAINT uq_upload_working_key UNIQUE (organization_id, working_key)
    )
    """,
    "CREATE INDEX ix_upload_creator ON app.upload (organization_id, created_by, created_at DESC)",
    "CREATE INDEX ix_upload_expires_at ON app.upload (expires_at) WHERE completed_at IS NULL",
    "ALTER TABLE app.upload ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.upload FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.upload"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    f"CREATE POLICY upload_creator ON app.upload AS RESTRICTIVE FOR SELECT USING {_CREATOR}",
    "CREATE POLICY upload_creator_update ON app.upload AS RESTRICTIVE FOR UPDATE"
    f" USING {_CREATOR} WITH CHECK {_CREATOR}",
    "CREATE TRIGGER trg_upload_scan_state BEFORE UPDATE ON app.upload"
    " FOR EACH ROW EXECUTE FUNCTION app.check_file_scan_transition()",
    "REVOKE ALL ON app.upload FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.upload TO app_rw",
    "GRANT UPDATE (file_id, scan_state, completed_at) ON app.upload TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.upload",
    "DROP TABLE app.organization_key",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
