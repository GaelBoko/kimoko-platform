"""E13.5a: the processing register is replaced by the administrator (value rules, DELETE).

Revision ID: e13_5a_private_proc_register
Revises: e12_4a_private_page_withdrawal
Create Date: 2026-12-28

DATABASE_DESIGN.md §6 (`processing_register`), §3.2; SEC-16; ADR 0096. `PUT
/admin/processing-register` replaces the whole register by a diff (insert, update, delete), so
`app_rw` receives `DELETE` (RLS `tenant_isolation` still bounds it to the active organisation).
The table gets its value rules: no blank text, at least one data category, one line per name.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e13_5a_private_proc_register"
down_revision: str | Sequence[str] | None = "e12_4a_private_page_withdrawal"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXT_COLUMNS = ("name", "purpose", "legal_basis", "retention")

UPGRADE = (
    *(
        f"ALTER TABLE app.processing_register ADD CONSTRAINT"
        f" ck_processing_register_{column}_not_blank CHECK (btrim({column}) <> '')"
        for column in _TEXT_COLUMNS
    ),
    "ALTER TABLE app.processing_register ADD CONSTRAINT"
    " ck_processing_register_data_categories_not_empty CHECK (cardinality(data_categories) > 0)",
    "ALTER TABLE app.processing_register ADD CONSTRAINT uq_processing_register_org_name"
    " UNIQUE (organization_id, name)",
    "GRANT DELETE ON app.processing_register TO app_rw",
)

DOWNGRADE = (
    "REVOKE DELETE ON app.processing_register FROM app_rw",
    "ALTER TABLE app.processing_register DROP CONSTRAINT uq_processing_register_org_name",
    "ALTER TABLE app.processing_register DROP CONSTRAINT"
    " ck_processing_register_data_categories_not_empty",
    *(
        f"ALTER TABLE app.processing_register DROP CONSTRAINT"
        f" ck_processing_register_{column}_not_blank"
        for column in reversed(_TEXT_COLUMNS)
    ),
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
