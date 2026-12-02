"""E1.5a role scope: an organisation membership only holds organisation roles, and a platform
role is only a platform role.

Revision ID: e1_5_private_role_scope
Revises: e1_4_private_platform_scope
Create Date: 2026-12-02

SECURITY_MODEL.md §5.1, DATABASE_DESIGN.md §6. `AccessPolicy` already ignores a role outside
the scope of the context (E1.3a); the database now refuses to store it (second level). The
check is declarative, without trigger: each table carries a constant generated column with the
scope it accepts, and the role reference becomes a composite key to `role (code, scope)`.
`guest_contributor` (scope `document`) therefore never enters `membership_role` (H-08: it
belongs to `document_member`, E4). Self-contained on purpose: a migration never imports code
that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e1_5_private_role_scope"
down_revision: str | Sequence[str] | None = "e1_4_private_platform_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE app.role ADD CONSTRAINT uq_role_code_scope UNIQUE (code, scope)",
    # A generated column cannot be written: app_rw keeps its table grants of E1.1 unchanged.
    "ALTER TABLE app.membership_role ADD COLUMN role_scope text NOT NULL"
    " GENERATED ALWAYS AS ('organization') STORED",
    "ALTER TABLE app.membership_role DROP CONSTRAINT fk_membership_role_role_code",
    "ALTER TABLE app.membership_role ADD CONSTRAINT fk_membership_role_role_scope"
    " FOREIGN KEY (role_code, role_scope) REFERENCES app.role (code, scope)",
    "ALTER TABLE app.platform_role ADD COLUMN role_scope text NOT NULL"
    " GENERATED ALWAYS AS ('platform') STORED",
    "ALTER TABLE app.platform_role DROP CONSTRAINT fk_platform_role_role_code",
    "ALTER TABLE app.platform_role ADD CONSTRAINT fk_platform_role_role_scope"
    " FOREIGN KEY (role_code, role_scope) REFERENCES app.role (code, scope)",
)

DOWNGRADE = (
    "ALTER TABLE app.platform_role DROP CONSTRAINT fk_platform_role_role_scope",
    "ALTER TABLE app.platform_role ADD CONSTRAINT fk_platform_role_role_code"
    " FOREIGN KEY (role_code) REFERENCES app.role (code)",
    "ALTER TABLE app.platform_role DROP COLUMN role_scope",
    "ALTER TABLE app.membership_role DROP CONSTRAINT fk_membership_role_role_scope",
    "ALTER TABLE app.membership_role ADD CONSTRAINT fk_membership_role_role_code"
    " FOREIGN KEY (role_code) REFERENCES app.role (code)",
    "ALTER TABLE app.membership_role DROP COLUMN role_scope",
    "ALTER TABLE app.role DROP CONSTRAINT uq_role_code_scope",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
