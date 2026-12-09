"""E4.3 draft pages: a change of block touches its page (`trg_block_touch_page`).

Revision ID: e4_3_private_page_touch
Revises: e4_1b_private_provenance
Create Date: 2026-12-07

API-03: the ETag of a page derives from `(id, updated_at)` and includes its blocks. The database
touches the page, so no write path can forget it. Blocks of an archived page never change (E5), so
the trigger only ever touches drafts. Self-contained: a migration never imports code.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4_3_private_page_touch"
down_revision: str | Sequence[str] | None = "e4_1b_private_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE FUNCTION app.touch_block_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF TG_OP <> 'DELETE' THEN
        UPDATE app.page SET updated_at = now() WHERE id = NEW.page_id;
      END IF;
      IF TG_OP <> 'INSERT' THEN
        UPDATE app.page SET updated_at = now() WHERE id = OLD.page_id;
      END IF;
      RETURN NULL;
    END
    $$
    """,
    "REVOKE ALL ON FUNCTION app.touch_block_page() FROM PUBLIC",
    "CREATE TRIGGER trg_block_touch_page AFTER INSERT OR UPDATE OR DELETE ON app.block"
    " FOR EACH ROW EXECUTE FUNCTION app.touch_block_page()",
)

DOWNGRADE = (
    "DROP TRIGGER trg_block_touch_page ON app.block",
    "DROP FUNCTION app.touch_block_page()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
