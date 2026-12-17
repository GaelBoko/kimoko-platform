"""E6.3a `block_derivative`: the thumbnail and the light copy of a block of an archived page.

Revision ID: e6_3a_private_block_derivative
Revises: e6_2_private_page_text
Create Date: 2026-12-15

DATABASE_DESIGN.md §14 (`block_derivative`), ADR 0043; H-20. A derivative is a recomputable copy
(never part of the seal): the table says which file of the bucket `derivatives` is the thumbnail
(`kind = 'thumbnail'`) or the light copy (`kind = 'light_copy'`) of which block, made by which
engine and from which content (`source_sha256`, the hash of the sealed file it was made from).

Not in the reference DDL, which links nothing to a derivative: without it the viewer (E9) and the
publisher (E8) could not tell which derivative belongs to which block.

- composite foreign keys `(page_id, organization_id)` and `(block_id, organization_id)`, so a
  derivative can never point at a page or block of another organisation (foreign key checks
  bypass RLS);
- `trg_block_derivative_consistency` (AFTER INSERT): the page is `archived`, the block belongs to
  it, and the file belongs to the organisation, is in `derivatives` and has the role of the kind;
- `uq_block_derivative_run` makes the task idempotent: one derivative of a kind per block, engine
  and version. A later engine adds a row, the reader takes the latest (`created_at`);
- rights: `app_rw` reads and inserts. No `UPDATE`, no `DELETE`: a row is a record of what was made.
  Erasure of a withdrawn page is E12.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e6_3a_private_block_derivative"
down_revision: str | Sequence[str] | None = "e6_2_private_page_text"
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
    CREATE TABLE app.block_derivative (
      id               uuid CONSTRAINT pk_block_derivative PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_block_derivative_organization_id
                         REFERENCES app.organization (id),
      page_id          uuid NOT NULL,
      block_id         uuid NOT NULL,
      kind             text NOT NULL,
      file_id          uuid NOT NULL CONSTRAINT fk_block_derivative_file_id
                         REFERENCES app.file_object (id),
      source_sha256    char(64) NOT NULL,
      engine           text NOT NULL,
      engine_version   text NOT NULL,
      created_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_block_derivative_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT fk_block_derivative_block FOREIGN KEY (block_id, organization_id)
        REFERENCES app.block (id, organization_id),
      CONSTRAINT uq_block_derivative_run UNIQUE (block_id, kind, engine, engine_version),
      CONSTRAINT ck_block_derivative_kind CHECK (kind IN ('thumbnail', 'light_copy')),
      CONSTRAINT ck_block_derivative_engine CHECK (engine <> '' AND engine_version <> '')
    )
    """,
    "CREATE INDEX ix_block_derivative_page ON app.block_derivative (page_id, organization_id)",
    "CREATE INDEX ix_block_derivative_block ON app.block_derivative"
    " (block_id, kind, created_at DESC)",
    "CREATE INDEX ix_block_derivative_file_id ON app.block_derivative (file_id)",
    # --- trigger ------------------------------------------------------------------------------
    """
    CREATE FUNCTION app.check_block_derivative() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM app.page p
                       JOIN app.block b
                         ON b.page_id = p.id AND b.organization_id = p.organization_id
                      WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
                        AND p.state = 'archived' AND b.id = NEW.block_id)
         OR NOT EXISTS (SELECT 1 FROM app.file_object f
                         WHERE f.id = NEW.file_id AND f.organization_id = NEW.organization_id
                           AND f.bucket = 'derivatives' AND f.role::text = NEW.kind) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'block_derivative_mismatch';
      END IF;
      RETURN NULL;
    END
    $$
    """,
    "CREATE TRIGGER trg_block_derivative_consistency AFTER INSERT ON app.block_derivative"
    " FOR EACH ROW EXECUTE FUNCTION app.check_block_derivative()",
    # --- RLS and rights -----------------------------------------------------------------------
    *_rls("block_derivative"),
    "REVOKE ALL ON app.block_derivative FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.block_derivative TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.block_derivative",
    "DROP FUNCTION app.check_block_derivative()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
