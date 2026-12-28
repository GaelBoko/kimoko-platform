"""E12.1c2: the options of a publication in force may change (`PATCH /publications/{id}`).

Revision ID: e12_1c2_private_pub_options
Revises: e11_3a_private_repr_block
Create Date: 2026-12-27

DATABASE_DESIGN.md §12; R17, H-03; ADR 0085. The author (or the archivist, the administrator)
prolongs, shortens or removes the end date of a publication and changes its download terms; the
publication copies both from its request, and both change together (a copy made again compares
them, ADR 0073).

- `app_rw` may update `expires_at` and `download_terms` of `app.publication`, besides `state` and
  `ended_at` (E11.2a). The other columns stay frozen.
- `publication_history` (append only, R17) takes a new event, `UPDATED`: the constraint is only
  widened, no row is touched. Downgrade: the narrower constraint comes back `NOT VALID`, so the
  `UPDATED` entries already written stay (the history is never rewritten) while new rows are
  checked against the catalogue of E11.2a again.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e12_1c2_private_pub_options"
down_revision: str | Sequence[str] | None = "e11_3a_private_repr_block"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS_E11 = (
    "'REQUESTED', 'AUTHORIZED', 'CHECK_FAILED', 'CHECK_OVERRIDDEN', 'PUBLISHED', 'PAGE_ADDED',"
    " 'PAGE_REMOVED', 'SUSPENDED', 'RESUMED', 'WITHDRAWN', 'EXPIRED', 'REPORTED', 'CANCELLED'"
)

UPGRADE = (
    "GRANT UPDATE (expires_at, download_terms) ON app.publication TO app_rw",
    "ALTER TABLE app.publication_history DROP CONSTRAINT ck_publication_history_event",
    "ALTER TABLE app.publication_history ADD CONSTRAINT ck_publication_history_event"
    f" CHECK (event IN ({_EVENTS_E11}, 'UPDATED'))",
)

DOWNGRADE = (
    "ALTER TABLE app.publication_history DROP CONSTRAINT ck_publication_history_event",
    "ALTER TABLE app.publication_history ADD CONSTRAINT ck_publication_history_event"
    f" CHECK (event IN ({_EVENTS_E11})) NOT VALID",
    "REVOKE UPDATE (expires_at, download_terms) ON app.publication FROM app_rw",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
