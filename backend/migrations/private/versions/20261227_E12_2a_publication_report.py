"""E12.2a: `publication_report`, the reports of the visitors filed for their organisation.

Revision ID: e12_2a_private_publication_report
Revises: e12_1c2_private_pub_options
Create Date: 2026-12-27

DATABASE_DESIGN.md §12 (`publication_report`), §2.2 (`report_reason`), §3.2; H-12, DB-13, SEC-16;
ADR 0086. Filled by the publisher from `pub.incoming_report` (same `id`: a collection run twice
inserts nothing twice). The contact is sealed with the organisation's key (DB-13); the message
is kept as written (the reference DDL), never copied to a journal.

- RLS `tenant_isolation`: a report is read by its organisation only (INV-5).
- Rights of `app_rw`: read and insert; update only the columns of the handling (E12.2b), the
  contact included, erased once handled (SEC-16). No `DELETE`: the 3-year purge of SEC-16 is
  decided later (ADR 0086).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e12_2a_private_publication_report"
down_revision: str | Sequence[str] | None = "e12_1c2_private_pub_options"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "CREATE TYPE app.report_reason AS ENUM"
    " ('illegal', 'personal_data', 'rights', 'error', 'other')",
    """
    CREATE TABLE app.publication_report (
      id                   uuid CONSTRAINT pk_publication_report PRIMARY KEY,
      organization_id      uuid NOT NULL CONSTRAINT fk_publication_report_organization_id
                             REFERENCES app.organization (id),
      publication_id       uuid NOT NULL,
      public_page_number   integer,
      reason               app.report_reason NOT NULL,
      message              text,
      reporter_contact_enc bytea,
      created_at           timestamptz NOT NULL,
      handled_by           uuid CONSTRAINT fk_publication_report_handled_by
                             REFERENCES app.app_user (id),
      handled_at           timestamptz,
      resolution           text,
      CONSTRAINT fk_publication_report_publication FOREIGN KEY (publication_id, organization_id)
        REFERENCES app.publication (id, organization_id),
      CONSTRAINT ck_report_handled CHECK ((handled_by IS NULL) = (handled_at IS NULL)),
      CONSTRAINT ck_publication_report_message CHECK (length(message) <= 4000),
      CONSTRAINT ck_publication_report_page CHECK (public_page_number >= 1)
    )
    """,
    # The queue of an organisation: the open reports first (E12.2b).
    "CREATE INDEX ix_publication_report_queue"
    " ON app.publication_report (organization_id, handled_at, created_at)",
    "CREATE INDEX ix_publication_report_publication ON app.publication_report (publication_id)",
    "CREATE INDEX ix_publication_report_handled_by ON app.publication_report (handled_by)"
    " WHERE handled_by IS NOT NULL",
    # Text of `kimoko.core.migrations.enable_tenant_rls`, frozen here (DATABASE_DESIGN.md §4.2).
    "ALTER TABLE app.publication_report ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.publication_report FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.publication_report"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    "GRANT SELECT, INSERT ON app.publication_report TO app_rw",
    "GRANT UPDATE (handled_by, handled_at, resolution, reporter_contact_enc)"
    " ON app.publication_report TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.publication_report",
    "DROP TYPE app.report_reason",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
