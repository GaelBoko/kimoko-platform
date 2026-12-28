"""E12.4b: a page leaves `archived` for `withdrawn` only with a request approved twice (H-02).

Revision ID: e12_4b_private_withdrawn_guard
Revises: e12_4a_private_page_withdrawal
Create Date: 2026-12-28

DATABASE_DESIGN.md §10 (`page_withdrawal`); ADR 0089. Second guarantee, in the database, of the
only write ever made to an archived page (INV-1): `trg_a_page_immutable` (E5.5) already refuses
any other change; `trg_page_withdrawn_approved` (BEFORE UPDATE OF state) refuses
`archived -> withdrawn` unless a request of the same organisation for this page carries both
approvals and is not cancelled (`withdrawal_not_approved`). `executed_at` is not required: the
service moves the page first, then writes `executed_at`, in the same transaction.

The function runs as the caller (SECURITY INVOKER): the request is read under the RLS of
`page_withdrawal`, so a request of another organisation never counts.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e12_4b_private_withdrawn_guard"
down_revision: str | Sequence[str] | None = "e12_4a_private_page_withdrawal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE FUNCTION app.check_page_withdrawn_approved() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- H-02, INV-1: the two approvals are the decision; nothing else withdraws a page.
      IF OLD.state = 'archived' AND NEW.state = 'withdrawn' AND NOT EXISTS (
           SELECT 1 FROM app.page_withdrawal w
            WHERE w.page_id = NEW.id AND w.organization_id = NEW.organization_id
              AND w.approved_by_admin IS NOT NULL AND w.approved_by_archivist IS NOT NULL
              AND w.cancelled_at IS NULL) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'withdrawal_not_approved';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_withdrawn_approved BEFORE UPDATE OF state ON app.page"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_withdrawn_approved()",
)

DOWNGRADE = (
    "DROP TRIGGER trg_page_withdrawn_approved ON app.page",
    "DROP FUNCTION app.check_page_withdrawn_approved()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
