"""E12.2a: `pub.incoming_report`, the only write of the public zone (ARCH-07).

Revision ID: e12_2a_public_incoming_report
Revises: e11_1_public_tables
Create Date: 2026-12-27

DATABASE_DESIGN.md §16, §3.3; ADR 0007, ADR 0086. A visitor's report lands here through
`public-api` (`public_reader`), which may only insert it: the default privileges of E0.6 give it
`SELECT` on every table of `pub`, taken back here, so a report can never be read again from the
public zone. The publisher (`publisher_writer`) reads it, files it in the private base and deletes
it: `INSERT` and `UPDATE` taken back too. No foreign key: a report on a publication withdrawn
meanwhile is dropped by the publisher, not refused here (the answer never tells, INV-9).
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e12_2a_public_incoming_report"
down_revision: str | Sequence[str] | None = "e11_1_public_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE pub.incoming_report (
      id                 uuid PRIMARY KEY,
      publication_id     uuid NOT NULL,
      public_page_number integer,
      reason             text NOT NULL,
      message            text,
      reporter_contact   text,
      created_at         timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT ck_pub_incoming_report_reason
        CHECK (reason IN ('illegal', 'personal_data', 'rights', 'error', 'other')),
      CONSTRAINT ck_pub_incoming_report_message CHECK (length(message) <= 4000),
      CONSTRAINT ck_pub_incoming_report_contact CHECK (length(reporter_contact) <= 320),
      CONSTRAINT ck_pub_incoming_report_page CHECK (public_page_number >= 1)
    )
    """,
    # The publisher collects the oldest first.
    "CREATE INDEX ix_pub_incoming_report_created_at ON pub.incoming_report (created_at, id)",
    # ARCH-07: insert only for the public API; read and delete only for the publisher.
    "REVOKE ALL ON pub.incoming_report FROM public_reader",
    "GRANT INSERT ON pub.incoming_report TO public_reader",
    "REVOKE ALL ON pub.incoming_report FROM publisher_writer",
    "GRANT SELECT, DELETE ON pub.incoming_report TO publisher_writer",
)

DOWNGRADE = ("DROP TABLE pub.incoming_report",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
