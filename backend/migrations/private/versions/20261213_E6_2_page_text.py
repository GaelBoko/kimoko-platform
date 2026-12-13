"""E6.2 `page_text`: the recognised text of a block of an archived page (derived).

Revision ID: e6_2_private_page_text
Revises: e5_7b_private_working_purge
Create Date: 2026-12-13

DATABASE_DESIGN.md §14 (`page_text`), §21 (full-text search); DB-14, H-20. The text is never part
of the seal: re-running a recogniser adds a row and moves `is_current`, the page and the archive
bucket are not touched.

Added to the reference DDL:
- `block_id` is NOT NULL: one current text per block is the rule (DB-14), and a NULL block would
  defeat both `uq_page_text_run` (idempotence of the task) and `uq_page_text_current`;
- composite foreign keys `(page_id, organization_id)` and `(block_id, organization_id)`, so a text
  can never point at a page or a block of another organisation (foreign key checks bypass RLS);
- `trg_page_text_consistency` (AFTER INSERT): the page is `archived`, the block belongs to it and
  the layout file belongs to the organisation (`file_object` has no `(id, organization_id)` key);
- `ck_page_text_engine`: engine and version are never empty (they are what makes a run unique);
- rights: `app_rw` reads and inserts; the only column it updates is `is_current`. No `DELETE`: a
  previous version stays as the record of what an older engine read (rows are recomputable, not
  disposable). Cryptographic erasure of a withdrawn page is E12.

Rerun order (E6.4): clear `is_current` of the old row first, then insert the new one, since
`uq_page_text_current` allows a single current row per block.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e6_2_private_page_text"
down_revision: str | Sequence[str] | None = "e5_7b_private_working_purge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rls(table: str) -> tuple[str, ...]:
    # Text of `kimoko.core.migrations.enable_tenant_rls`, frozen here (DATABASE_DESIGN.md §4.2).
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


UPGRADE = (
    """
    CREATE TABLE app.page_text (
      id               uuid CONSTRAINT pk_page_text PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_page_text_organization_id
                         REFERENCES app.organization (id),
      page_id          uuid NOT NULL,
      block_id         uuid NOT NULL,
      engine           text NOT NULL,
      engine_version   text NOT NULL,
      is_current       boolean NOT NULL DEFAULT true,
      plain_text       text NOT NULL,
      layout_file_id   uuid CONSTRAINT fk_page_text_layout_file_id REFERENCES app.file_object (id),
      quality_score    real,
      search_vector    tsvector GENERATED ALWAYS AS
                         (to_tsvector('app.french_unaccent', plain_text)) STORED,
      created_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_page_text_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT fk_page_text_block FOREIGN KEY (block_id, organization_id)
        REFERENCES app.block (id, organization_id),
      CONSTRAINT uq_page_text_run UNIQUE (block_id, engine, engine_version),
      CONSTRAINT ck_page_text_quality
        CHECK (quality_score IS NULL OR quality_score BETWEEN 0 AND 1),
      CONSTRAINT ck_page_text_engine CHECK (engine <> '' AND engine_version <> '')
    )
    """,
    "CREATE UNIQUE INDEX uq_page_text_current ON app.page_text (block_id) WHERE is_current",
    "CREATE INDEX ix_page_text_fts ON app.page_text USING gin (search_vector) WHERE is_current",
    "CREATE INDEX ix_page_text_org_page ON app.page_text (organization_id, page_id)"
    " WHERE is_current",
    "CREATE INDEX ix_page_text_quality ON app.page_text (organization_id, quality_score)"
    " WHERE is_current",
    "CREATE INDEX ix_page_text_page ON app.page_text (page_id, organization_id)",
    "CREATE INDEX ix_page_text_layout_file_id ON app.page_text (layout_file_id)"
    " WHERE layout_file_id IS NOT NULL",
    # --- trigger ------------------------------------------------------------------------------
    """
    CREATE FUNCTION app.check_page_text() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM app.page p
                       JOIN app.block b
                         ON b.page_id = p.id AND b.organization_id = p.organization_id
                      WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
                        AND p.state = 'archived' AND b.id = NEW.block_id)
         OR (NEW.layout_file_id IS NOT NULL AND NOT EXISTS (
               SELECT 1 FROM app.file_object f
                WHERE f.id = NEW.layout_file_id AND f.organization_id = NEW.organization_id)) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'page_text_mismatch';
      END IF;
      RETURN NULL;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_text_consistency AFTER INSERT ON app.page_text"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_text()",
    # --- RLS and rights -----------------------------------------------------------------------
    *_rls("page_text"),
    "REVOKE ALL ON app.page_text FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.page_text TO app_rw",
    "GRANT UPDATE (is_current) ON app.page_text TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.page_text",
    "DROP FUNCTION app.check_page_text()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
