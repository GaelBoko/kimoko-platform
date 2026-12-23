"""E11.3a: the block a public file belongs to (`public_representation.block_id`).

Revision ID: e11_3a_private_repr_block
Revises: e11_2a_private_publisher
Create Date: 2026-12-23

DATABASE_DESIGN.md §12; H-23; ADR 0070. The files of a block published apart (thumbnail and light
copy of an image, cleaned PDF of a PDF block) are rows of `public_representation` like those of
the page: `block_id` says which block they show, NULL for the files of the whole page. The
withdrawal (H-23) needs every key of a copy to delete it.

- Nullable column, composite foreign key `(block_id, organization_id)` to `block`: a file never
  points at a block of another organisation.
- `app_rw` already inserts whole rows (ADR 0067); no new grant, the column is never updated.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e11_3a_private_repr_block"
down_revision: str | Sequence[str] | None = "e11_2a_private_publisher"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE app.public_representation ADD COLUMN block_id uuid",
    "ALTER TABLE app.public_representation ADD CONSTRAINT fk_public_representation_block"
    " FOREIGN KEY (block_id, organization_id) REFERENCES app.block (id, organization_id)",
    "CREATE INDEX ix_public_representation_block ON app.public_representation"
    " (block_id, organization_id) WHERE block_id IS NOT NULL",
)

DOWNGRADE = (
    "DROP INDEX app.ix_public_representation_block",
    "ALTER TABLE app.public_representation DROP CONSTRAINT fk_public_representation_block",
    "ALTER TABLE app.public_representation DROP COLUMN block_id",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
