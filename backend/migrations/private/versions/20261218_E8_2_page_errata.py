"""E8.2 `v_page_errata`: the archived errata of a page (the reference shown on the page).

Revision ID: e8_2_private_page_errata
Revises: e8_1_private_document_seal
Create Date: 2026-12-18

DATABASE_DESIGN.md §15.2, DOMAIN_MODEL.md §9.9 (R3, DOM-03), INV-4, INV-9.

- The view keeps the errata that are `archived`: an erratum in construction never shows on the page
  it corrects, whoever reads it.
- `security_invoker = true`: the RLS of `app.page` applies to the reader of the view (INV-5), not
  to its owner.
- `trg_page_erratum_target` (E4.1a) already checks that an erratum corrects an archived page of the
  same document, and `check_page_insert` (E8.1) that the document is not sealed: no table changes.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e8_2_private_page_errata"
down_revision: str | Sequence[str] | None = "e8_1_private_document_seal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE VIEW app.v_page_errata WITH (security_invoker = true) AS
    SELECT corrected.id AS page_id, erratum.id AS erratum_page_id, erratum.number AS erratum_number
    FROM app.page corrected
    JOIN app.page erratum ON erratum.corrects_page_id = corrected.id AND erratum.state = 'archived'
    """,
    "GRANT SELECT ON app.v_page_errata TO app_rw",
)

DOWNGRADE = ("DROP VIEW app.v_page_errata",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
