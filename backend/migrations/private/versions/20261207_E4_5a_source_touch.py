"""E4.5a sources: a citation touches its draft page; only drafts are ever touched.

Revision ID: e4_5a_private_source_touch
Revises: e4_3_private_page_touch
Create Date: 2026-12-07

API-03: the ETag of a page includes the sources of its blocks, so `block_source` touches the page
(`trg_block_source_touch_page`). `app.touch_block_page` now touches drafts only: the trust of a
block changes after archiving (API-07) and an archived page is never updated (INV-1).
Self-contained: a migration never imports code.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4_5a_private_source_touch"
down_revision: str | Sequence[str] | None = "e4_3_private_page_touch"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _touch_block_page(only_drafts: str) -> str:
    return f"""
    CREATE OR REPLACE FUNCTION app.touch_block_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF TG_OP <> 'DELETE' THEN
        UPDATE app.page SET updated_at = now() WHERE id = NEW.page_id{only_drafts};
      END IF;
      IF TG_OP <> 'INSERT' THEN
        UPDATE app.page SET updated_at = now() WHERE id = OLD.page_id{only_drafts};
      END IF;
      RETURN NULL;
    END
    $$
    """  # noqa: S608 - literal DDL, no input enters this statement


UPGRADE = (
    _touch_block_page(" AND state = 'draft'"),
    """
    CREATE FUNCTION app.touch_block_source_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    DECLARE
      cited uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.block_id ELSE NEW.block_id END;
    BEGIN
      UPDATE app.page SET updated_at = now()
        WHERE id = (SELECT b.page_id FROM app.block b WHERE b.id = cited) AND state = 'draft';
      RETURN NULL;
    END
    $$
    """,
    "REVOKE ALL ON FUNCTION app.touch_block_source_page() FROM PUBLIC",
    "CREATE TRIGGER trg_block_source_touch_page AFTER INSERT OR UPDATE OR DELETE"
    " ON app.block_source FOR EACH ROW EXECUTE FUNCTION app.touch_block_source_page()",
)

DOWNGRADE = (
    "DROP TRIGGER trg_block_source_touch_page ON app.block_source",
    "DROP FUNCTION app.touch_block_source_page()",
    _touch_block_page(""),
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
