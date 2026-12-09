"""E5.4a `page_seal` (append-only seal of an archived page) and `page_key` (DEK of a page).

Revision ID: e5_4a_private_page_seal_key
Revises: e4_5c_private_draft_consents
Create Date: 2026-12-09

DATABASE_DESIGN.md §10, §14; ADR 0006 (key per page, cryptographic erasure), DB-22. Schema only:
the archiving service is E5.4b/c, the immutability triggers of `page`, `block` and `block_source`
are E5.5.

Added to the reference DDL:
- composite foreign keys `(page_id, organization_id)` to `page`, so a seal or a key can never
  point at a page of another organisation (foreign key checks bypass RLS);
- named constraints, hexadecimal checks on hashes, indexes of foreign keys;
- `trg_page_seal_consistency` also checks that the manifest file belongs to the organisation of
  the seal (`file_object` has no `(id, organization_id)` key to make it a foreign key);
- `trg_a_page_key_no_delete` (+ `_truncate`): a key row is never deleted, the owner included.
  `REVOKE` already protects `app_rw`; without this a deleted row would be a shredding with no
  trace. Shredding is the single UPDATE `wrapped_dek -> NULL` (H-02).

Order inside the archiving transaction: the page is updated (`state`, `sealed_hash`) BEFORE the
seal is inserted, since `manifest_sha256` must equal `page.sealed_hash` at insertion.
The `page_key` row exists from the draft stage on: the archive object is written with it.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e5_4a_private_page_seal_key"
down_revision: str | Sequence[str] | None = "e4_5c_private_draft_consents"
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


def _function(name: str, body: str) -> str:
    return (
        f"CREATE FUNCTION app.{name}() RETURNS trigger\n"
        "  LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$\n"
        f"BEGIN\n{body}\nEND\n$$"
    )


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    """
    CREATE TABLE app.page_seal (
      page_id           uuid CONSTRAINT pk_page_seal PRIMARY KEY,
      organization_id   uuid NOT NULL CONSTRAINT fk_page_seal_organization_id
                          REFERENCES app.organization (id),
      manifest_file_id  uuid NOT NULL CONSTRAINT fk_page_seal_manifest_file_id
                          REFERENCES app.file_object (id),
      manifest_sha256   char(64) NOT NULL,
      manifest_version  smallint NOT NULL DEFAULT 1,
      hash_algorithm    text NOT NULL DEFAULT 'sha256',
      sealed_at         timestamptz NOT NULL,
      sealed_by         uuid NOT NULL CONSTRAINT fk_page_seal_sealed_by
                          REFERENCES app.app_user (id),
      tsa_token         bytea,
      audit_entry_id    uuid NOT NULL,
      CONSTRAINT fk_page_seal_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT ck_page_seal_sha256 CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_page_seal_version CHECK (manifest_version >= 1),
      CONSTRAINT ck_page_seal_algorithm CHECK (hash_algorithm = 'sha256')
    )
    """,
    "CREATE INDEX ix_page_seal_manifest_file_id ON app.page_seal (manifest_file_id)",
    "CREATE INDEX ix_page_seal_sealed_by ON app.page_seal (sealed_by)",
    "CREATE INDEX ix_page_seal_org_sealed_at ON app.page_seal (organization_id, sealed_at)",
    """
    CREATE TABLE app.page_key (
      page_id          uuid CONSTRAINT pk_page_key PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_page_key_organization_id
                         REFERENCES app.organization (id),
      kek_ref          text NOT NULL,
      wrapped_dek      bytea,
      shredded_at      timestamptz,
      shredded_by      uuid CONSTRAINT fk_page_key_shredded_by REFERENCES app.app_user (id),
      CONSTRAINT fk_page_key_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT ck_page_key_kek_ref CHECK (kek_ref <> ''),
      CONSTRAINT ck_page_key_shred CHECK ((wrapped_dek IS NULL) = (shredded_at IS NOT NULL)),
      CONSTRAINT ck_page_key_shred_by CHECK ((shredded_at IS NULL) = (shredded_by IS NULL))
    )
    """,
    "CREATE INDEX ix_page_key_org ON app.page_key (organization_id)",
    "CREATE INDEX ix_page_key_shredded_by ON app.page_key (shredded_by)"
    " WHERE shredded_by IS NOT NULL",
    # --- triggers -----------------------------------------------------------------------------
    _function(
        "check_page_seal",
        f"""
  IF NOT EXISTS (SELECT 1 FROM app.page p
                  WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
                    AND p.state = 'archived' AND p.sealed_hash = NEW.manifest_sha256)
     OR NOT EXISTS (SELECT 1 FROM app.file_object f
                     WHERE f.id = NEW.manifest_file_id
                       AND f.organization_id = NEW.organization_id) THEN
    {_raise("seal_mismatch")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_page_seal_consistency BEFORE INSERT ON app.page_seal"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_seal()",
    "CREATE TRIGGER trg_a_append_only BEFORE UPDATE OR DELETE ON app.page_seal"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_append_only()",
    "CREATE TRIGGER trg_a_append_only_truncate BEFORE TRUNCATE ON app.page_seal"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_append_only()",
    _function(
        "check_page_key_shred",
        f"""
  IF OLD.wrapped_dek IS NULL OR NEW.wrapped_dek IS NOT NULL
     OR NEW.kek_ref IS DISTINCT FROM OLD.kek_ref
     OR NEW.page_id IS DISTINCT FROM OLD.page_id
     OR NEW.organization_id IS DISTINCT FROM OLD.organization_id THEN
    {_raise("page_key_immutable")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_page_key_shred_once BEFORE UPDATE ON app.page_key"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_key_shred()",
    _function("refuse_page_key_delete", _raise("page_key_immutable")),
    "CREATE TRIGGER trg_a_page_key_no_delete BEFORE DELETE ON app.page_key"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_page_key_delete()",
    "CREATE TRIGGER trg_a_page_key_no_delete_truncate BEFORE TRUNCATE ON app.page_key"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_page_key_delete()",
    # --- RLS and rights -----------------------------------------------------------------------
    *_rls("page_seal"),
    *_rls("page_key"),
    "REVOKE ALL ON app.page_seal, app.page_key FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.page_seal TO app_rw",
    "GRANT SELECT, INSERT ON app.page_key TO app_rw",
    "GRANT UPDATE (wrapped_dek, shredded_at, shredded_by) ON app.page_key TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.page_key",
    "DROP TABLE app.page_seal",
    "DROP FUNCTION app.refuse_page_key_delete()",
    "DROP FUNCTION app.check_page_key_shred()",
    "DROP FUNCTION app.check_page_seal()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
