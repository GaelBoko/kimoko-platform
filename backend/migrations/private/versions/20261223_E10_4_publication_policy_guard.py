"""E10.4b guard: a rule of an organisation never weakens the global rule it parameterises.

Revision ID: e10_4_private_policy_guard
Revises: e10_2_private_publication_scope
Create Date: 2026-12-23

DATABASE_DESIGN.md §12, API-12, INV-11, ADR 0065.

An organisation sets parameters of a global rule: a new row (`organization_id` set, next version).
The trigger compares it with the latest global version of the same code and refuses (message code
in `MESSAGE`, `P0001`):

- `policy_unknown_rule`: no global rule has that code;
- `policy_family_changed`: another family;
- `policy_severity_weakened`: a lower severity (`blocking` > `warning` > `info`);
- `policy_rejection_weakened`: not a definitive rejection while the global rule is one;
- `policy_blocking_disabled`: inactive while the global rule is blocking and active;
- `policy_inactive_enabled`: active while the global rule is not (phase 2 rules, DB-27).

Raising a severity or a parameter is allowed. Applies to `INSERT` and `UPDATE`, whoever the role
(the owner too). The service computes the same merge when it reads (a global rule hardened later
still wins), this trigger is the guard at write time.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e10_4_private_policy_guard"
down_revision: str | Sequence[str] | None = "e10_2_private_publication_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _refuse(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    f"""
    CREATE FUNCTION app.publication_policy_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE g app.publication_policy%ROWTYPE;
    BEGIN
      SELECT * INTO g FROM app.publication_policy
       WHERE organization_id IS NULL AND code = NEW.code ORDER BY version DESC LIMIT 1;
      IF NOT FOUND THEN {_refuse("policy_unknown_rule")} END IF;
      IF NEW.family <> g.family THEN {_refuse("policy_family_changed")} END IF;
      IF (CASE NEW.severity WHEN 'blocking' THEN 3 WHEN 'warning' THEN 2 ELSE 1 END)
         < (CASE g.severity WHEN 'blocking' THEN 3 WHEN 'warning' THEN 2 ELSE 1 END) THEN
        {_refuse("policy_severity_weakened")}
      END IF;
      IF g.rejects_definitively AND NOT NEW.rejects_definitively THEN
        {_refuse("policy_rejection_weakened")}
      END IF;
      IF g.is_active AND g.severity = 'blocking' AND NOT NEW.is_active THEN
        {_refuse("policy_blocking_disabled")}
      END IF;
      IF NEW.is_active AND NOT g.is_active THEN {_refuse("policy_inactive_enabled")} END IF;
      RETURN NEW;
    END $$
    """,
    "CREATE TRIGGER trg_publication_policy_guard BEFORE INSERT OR UPDATE ON app.publication_policy"
    " FOR EACH ROW WHEN (NEW.organization_id IS NOT NULL)"
    " EXECUTE FUNCTION app.publication_policy_guard()",
)

DOWNGRADE = (
    "DROP TRIGGER trg_publication_policy_guard ON app.publication_policy",
    "DROP FUNCTION app.publication_policy_guard()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
