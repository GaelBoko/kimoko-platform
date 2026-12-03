"""E1.1 identity of kimoko_private: organizations, members, roles, processing register.

Revision ID: e1_1_private_identity
Revises: e0_6_private_foundation
Create Date: 2026-12-01

DATABASE_DESIGN.md §3.2 (rights), §4 (RLS), §6 (tables), §18.1 (roles), §23 (E1); DB-08.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1_1_private_identity"
down_revision: str | Sequence[str] | None = "e0_6_private_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Content tables of this migration: tenant isolation by RLS (§4.1, INV-5). The finer rules stay
# in AccessPolicy (DB-02).
TENANT_TABLES = ("membership", "membership_role", "processing_register")

# Reference data (§18.1, DOMAIN_MODEL.md §2.4); changed only by a later migration.
ROLES = (
    ("visitor", "Visiteur", "organization", 1),
    ("author", "Auteur", "organization", 1),
    ("guest_contributor", "Contributeur invité", "document", 1),  # H-08
    ("archivist", "Archiviste référent", "organization", 1),
    ("validator", "Validateur (pairs)", "organization", 2),
    ("org_admin", "Administrateur d'organisation", "organization", 1),
    ("central_supervisor", "Supervision centrale", "platform", 1),
    ("platform_operator", "Exploitant technique", "platform", 1),
)

TABLES = (
    """
    CREATE TABLE app.organization (
      id               uuid CONSTRAINT pk_organization PRIMARY KEY,
      slug             text NOT NULL
                       CONSTRAINT ck_organization_slug CHECK (slug ~ '^[a-z0-9-]{2,64}$'),
      name             text NOT NULL,
      is_main          boolean NOT NULL DEFAULT false,
      hosting_country  char(2) NOT NULL
                       CONSTRAINT ck_organization_hosting_country
                       CHECK (hosting_country ~ '^[A-Z]{2}$'),
      settings         jsonb NOT NULL DEFAULT '{}'::jsonb
                       CONSTRAINT ck_organization_settings_object
                       CHECK (jsonb_typeof(settings) = 'object'),
      public_profile   jsonb NOT NULL DEFAULT '{}'::jsonb
                       CONSTRAINT ck_organization_public_profile_object
                       CHECK (jsonb_typeof(public_profile) = 'object'),
      created_at       timestamptz NOT NULL DEFAULT now(),
      updated_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT uq_organization_slug UNIQUE (slug)
    )
    """,
    # At most one main organization.
    "CREATE UNIQUE INDEX uq_organization_one_main ON app.organization (is_main) WHERE is_main",
    """
    CREATE TABLE app.app_user (
      id               uuid CONSTRAINT pk_app_user PRIMARY KEY,
      keycloak_sub     text NOT NULL,
      display_name     text NOT NULL,
      email            text NOT NULL,
      orcid            text CONSTRAINT ck_app_user_orcid
                       CHECK (orcid ~ '^\\d{4}-\\d{4}-\\d{4}-\\d{3}[\\dX]$'),
      locale           text NOT NULL DEFAULT 'fr',
      created_at       timestamptz NOT NULL DEFAULT now(),
      disabled_at      timestamptz,
      CONSTRAINT uq_app_user_keycloak_sub UNIQUE (keycloak_sub)
    )
    """,
    """
    CREATE TABLE app.role (
      code                  text CONSTRAINT pk_role PRIMARY KEY,
      label_fr              text NOT NULL,
      scope                 text NOT NULL
                            CONSTRAINT ck_role_scope
                            CHECK (scope IN ('organization', 'document', 'platform')),
      available_from_phase  smallint NOT NULL DEFAULT 1
                            CONSTRAINT ck_role_available_from_phase
                            CHECK (available_from_phase BETWEEN 1 AND 4)
    )
    """,
    """
    CREATE TABLE app.membership (
      id               uuid CONSTRAINT pk_membership PRIMARY KEY,
      organization_id  uuid NOT NULL
                       CONSTRAINT fk_membership_organization_id REFERENCES app.organization (id),
      user_id          uuid NOT NULL
                       CONSTRAINT fk_membership_user_id REFERENCES app.app_user (id),
      created_at       timestamptz NOT NULL DEFAULT now(),
      revoked_at       timestamptz,
      CONSTRAINT uq_membership_org_user UNIQUE (organization_id, user_id),
      -- Target of the composite key of membership_role (DB-08).
      CONSTRAINT uq_membership_id_organization_id UNIQUE (id, organization_id)
    )
    """,
    "CREATE INDEX ix_membership_user_id ON app.membership (user_id)",
    """
    CREATE TABLE app.membership_role (
      membership_id    uuid NOT NULL,
      organization_id  uuid NOT NULL
                       CONSTRAINT fk_membership_role_organization_id
                       REFERENCES app.organization (id),
      role_code        text NOT NULL
                       CONSTRAINT fk_membership_role_role_code REFERENCES app.role (code),
      granted_by       uuid CONSTRAINT fk_membership_role_granted_by REFERENCES app.app_user (id),
      granted_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT pk_membership_role PRIMARY KEY (membership_id, role_code),
      -- DB-08: organization_id is copied for the RLS; the composite key keeps it equal to the
      -- organization of the membership.
      CONSTRAINT fk_membership_role_membership
        FOREIGN KEY (membership_id, organization_id)
        REFERENCES app.membership (id, organization_id)
    )
    """,
    # Members holding a role in an organization (last org_admin, API-05).
    "CREATE INDEX ix_membership_role_organization_id_role_code"
    " ON app.membership_role (organization_id, role_code)",
    """
    CREATE TABLE app.platform_role (
      user_id          uuid NOT NULL
                       CONSTRAINT fk_platform_role_user_id REFERENCES app.app_user (id),
      role_code        text NOT NULL
                       CONSTRAINT fk_platform_role_role_code REFERENCES app.role (code),
      granted_by       uuid CONSTRAINT fk_platform_role_granted_by REFERENCES app.app_user (id),
      granted_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT pk_platform_role PRIMARY KEY (user_id, role_code)
    )
    """,
    """
    CREATE TABLE app.processing_register (
      id               uuid CONSTRAINT pk_processing_register PRIMARY KEY,
      organization_id  uuid NOT NULL
                       CONSTRAINT fk_processing_register_organization_id
                       REFERENCES app.organization (id),
      name             text NOT NULL,
      purpose          text NOT NULL,
      legal_basis      text NOT NULL,
      data_categories  text[] NOT NULL,
      retention        text NOT NULL,
      updated_at       timestamptz NOT NULL DEFAULT now(),
      updated_by       uuid
                       CONSTRAINT fk_processing_register_updated_by REFERENCES app.app_user (id)
    )
    """,
    "CREATE INDEX ix_processing_register_organization_id"
    " ON app.processing_register (organization_id)",
)

# trg_z_touch_updated_at (DB-24) on the tables that have updated_at.
TRIGGERS = tuple(
    f"CREATE TRIGGER trg_z_touch_updated_at BEFORE UPDATE ON app.{table}"
    " FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at()"
    for table in ("organization", "processing_register")
)

RLS = tuple(
    statement
    for table in TENANT_TABLES
    for statement in (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )
)

# Rights of app_rw (§3.2); nothing for PUBLIC. Revocation by revoked_at / disabled_at.
GRANTS = (
    "REVOKE ALL ON app.organization, app.app_user, app.role, app.membership,"
    " app.membership_role, app.platform_role, app.processing_register FROM PUBLIC",
    "GRANT SELECT, INSERT, UPDATE ON app.organization, app.app_user, app.membership,"
    " app.processing_register TO app_rw",
    "GRANT SELECT ON app.role TO app_rw",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON app.membership_role, app.platform_role TO app_rw",
)

DOWNGRADE = tuple(
    f"DROP TABLE app.{table}"
    for table in (
        "processing_register",
        "platform_role",
        "membership_role",
        "membership",
        "role",
        "app_user",
        "organization",
    )
)


def upgrade() -> None:
    for statement in (*TABLES, *TRIGGERS, *RLS, *GRANTS):
        op.execute(statement)
    role = sa.table(
        "role",
        sa.column("code", sa.Text),
        sa.column("label_fr", sa.Text),
        sa.column("scope", sa.Text),
        sa.column("available_from_phase", sa.SmallInteger),
        schema="app",
    )
    op.bulk_insert(
        role,
        [
            {"code": code, "label_fr": label, "scope": scope, "available_from_phase": phase}
            for code, label, scope, phase in ROLES
        ],
    )


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
