"""E2.5 idempotent requests: `idempotency_key` (API_SPECIFICATION.md §5.1).

Revision ID: e2_5_private_idempotency_key
Revises: e2_2b_private_audit_verification
Create Date: 2026-12-04

DATABASE_DESIGN.md §13.3. The first response to a request carrying `Idempotency-Key` is stored in
the same transaction as the action (ARCHITECTURE.md §8.1); a replay returns it, a different
request under the same key is refused (`409 IDEMPOTENCY_KEY_REUSED`).

Added to the reference DDL: `response_headers` (the replayed headers, `Location` only), so that a
`202` replay still says where its report is.

Global table (no `tenant_isolation`): the key belongs to a user, whatever the organisation
(§4.3). RLS still restricts reads and inserts to the user of the transaction
(`own_idempotency_key`, `app.current_app_user()`), and deletion to keys older than 7 days in a
platform transaction without user: the daily purge `core.purge_idempotency_keys` (§13.6). No
UPDATE: a stored response never changes.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_5_private_idempotency_key"
down_revision: str | Sequence[str] | None = "e2_2b_private_audit_verification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PURGE = (
    "pg_catalog.current_setting('app.platform_scope', true) = 'on'"
    " AND app.current_app_user() IS NULL"
    " AND created_at < now() - interval '7 days'"
)

UPGRADE = (
    """
    CREATE TABLE app.idempotency_key (
      user_id           uuid NOT NULL CONSTRAINT fk_idempotency_key_user_id
                          REFERENCES app.app_user (id),
      key               text NOT NULL,
      organization_id   uuid,
      method_path       text NOT NULL,
      request_hash      char(64) NOT NULL,
      response_status   integer NOT NULL,
      response_body     jsonb NOT NULL,
      response_headers  jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at        timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT pk_idempotency_key PRIMARY KEY (user_id, key),
      CONSTRAINT ck_idempotency_key_length CHECK (length(key) BETWEEN 8 AND 128),
      CONSTRAINT ck_idempotency_key_hash CHECK (request_hash ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_idempotency_key_status CHECK (response_status BETWEEN 200 AND 299),
      CONSTRAINT ck_idempotency_key_headers CHECK (jsonb_typeof(response_headers) = 'object')
    )
    """,
    "CREATE INDEX ix_idempotency_key_created_at ON app.idempotency_key (created_at)",
    "ALTER TABLE app.idempotency_key ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.idempotency_key FORCE ROW LEVEL SECURITY",
    "CREATE POLICY own_idempotency_key ON app.idempotency_key FOR SELECT"
    " USING (user_id = app.current_app_user())",
    "CREATE POLICY own_idempotency_key_insert ON app.idempotency_key FOR INSERT"
    " WITH CHECK (user_id = app.current_app_user())",
    # A DELETE with a WHERE clause also needs the SELECT policies: both are limited to the purge
    # (platform scope, no user) and to keys older than 7 days.
    f"CREATE POLICY expired_idempotency_key ON app.idempotency_key FOR SELECT USING ({_PURGE})",
    "CREATE POLICY expired_idempotency_key_delete ON app.idempotency_key FOR DELETE"
    f" USING ({_PURGE})",
    "REVOKE ALL ON app.idempotency_key FROM PUBLIC",
    "GRANT SELECT, INSERT, DELETE ON app.idempotency_key TO app_rw",
)

DOWNGRADE = ("DROP TABLE app.idempotency_key",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
