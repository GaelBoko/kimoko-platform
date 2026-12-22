"""E10.1 publication requests, scope, authorisation, check rules, runs and results.

Revision ID: e10_1_private_publication
Revises: e8_4_private_continuation_cycle
Create Date: 2026-12-21

DATABASE_DESIGN.md §12, §15.1, §4.4, DOMAIN_MODEL.md §9.11, §9.12 (R14, R15, DOM-07, DB-16, DB-17,
DB-27), INV-3, INV-11, INV-12.

- Types: `publication_request_state`, `scope_item_type`, `check_outcome`, `check_severity`. The type
  `publication_state` (a publication in force) comes with the publisher tables, in E11.2.
- Tables, as in the reference DDL; every reference to a table of the organisation is a composite
  foreign key `(id, organization_id)`, so a row can never point at another organisation's row.
- `publication_policy`: global rules (`organization_id IS NULL`, readable by every organisation) and
  rules of an organisation. Two permissive policies (`policy_read`, `policy_write`, §4.4) replace
  the usual `tenant_isolation`: an organisation reads the global rules and its own, writes its own
  only; `app_rw` cannot write a global rule. The rules are versioned: a change is a new row, so
  `app_rw` has no `UPDATE` there.
- The 14 global rules of phase 1 are seeded at version 1, with fixed identifiers (uuid5 of the
  code). `privacy.signatures` is active and will answer `skipped` (DB-27);
  `consent.living_person_sheet` is inactive until phase 2. Severities are those of the reference:
  no rule is weakened here.
- `v_publication_run_ready` (INV-11): a run is ready when every *blocking* result is `passed`, or
  `uncertain` and lifted by a person; `rejected` when a definitive-rejection rule is not `passed`.
  `security_invoker = true`: the RLS of the tables applies to the reader. A run that lacks a result
  for an active blocking rule is incomplete: the service of E10.3 checks it (DATABASE_DESIGN §15.1).
- Rights: `app_rw` reads and inserts everywhere; it updates only what a service changes after the
  insert (the state of a request and its options, the end of a run, the lifting of a result). No
  `DELETE`: a request, an authorisation and a result are records. The scope items are inserted only
  here; E10.2 decides how a draft's scope is replaced.

Not here: the endpoints, the scope resolution, the checks, the audit operations (E10.2 and after).
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID, uuid5

from alembic import op

revision: str = "e10_1_private_publication"
down_revision: str | Sequence[str] | None = "e8_4_private_continuation_cycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RULE_NAMESPACE = UUID("6f1c2a9e-3b0d-4c57-9a64-0d1e5b7f8a10")

# code, family, severity, rejects definitively, active, French name (DOMAIN_MODEL.md §9.12).
_RULES: tuple[tuple[str, str, str, bool, bool, str], ...] = (
    ("integrity.archived", "integrity", "blocking", False, True, "Pages archivées"),
    ("integrity.hash", "integrity", "blocking", False, True, "Empreintes et sceaux"),
    ("scope.exact", "scope", "blocking", False, True, "Contenu conforme au périmètre"),
    ("security.antivirus", "security", "blocking", True, True, "Analyse antivirus"),
    ("security.formats", "security", "blocking", False, True, "Formats autorisés"),
    ("privacy.pii", "privacy", "blocking", False, True, "Données personnelles"),
    ("privacy.signatures", "privacy", "warning", False, True, "Signatures manuscrites"),
    ("hidden_metadata.strip", "hidden_metadata", "blocking", False, True, "Métadonnées cachées"),
    ("quality.legibility", "quality", "warning", False, True, "Lisibilité"),
    ("identification.org_rights", "identification", "blocking", False, True, "Droits de diffusion"),
    ("consent.required", "consent", "blocking", False, True, "Consentements requis"),
    ("consent.sacred", "consent", "blocking", True, True, "Savoirs sacrés ou restreints"),
    ("consent.living_person_sheet", "consent", "blocking", False, False, "Fiches de personnes"),
    ("sources.unsourced", "sources", "info", False, True, "Contenus non sourcés"),
)


def _rls(table: str) -> tuple[str, ...]:
    # Text of `kimoko.core.migrations.enable_tenant_rls`, frozen here (DATABASE_DESIGN.md §4.2).
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


def _seed() -> tuple[str, ...]:
    rows = ", ".join(
        f"('{uuid5(_RULE_NAMESPACE, code)}', '{code}', 1, '{family}', '{severity}',"
        f" {str(rejects).lower()}, {str(active).lower()}, '{name.replace(chr(39), chr(39) * 2)}')"
        for code, family, severity, rejects, active, name in _RULES
    )
    return (
        "INSERT INTO app.publication_policy (id, code, version, family, severity,"
        " rejects_definitively, is_active, name_fr)"
        f" VALUES {rows}",
    )


UPGRADE = (
    """
    CREATE TYPE app.publication_request_state AS ENUM ('draft', 'awaiting_authorization',
      'authorized', 'checking', 'needs_correction', 'rejected', 'ready', 'published', 'suspended',
      'withdrawn', 'expired', 'cancelled')
    """,
    "CREATE TYPE app.scope_item_type AS ENUM ('document', 'page', 'block')",
    "CREATE TYPE app.check_outcome AS ENUM ('passed', 'failed', 'uncertain', 'error', 'skipped')",
    "CREATE TYPE app.check_severity AS ENUM ('blocking', 'warning', 'info')",
    """
    CREATE TABLE app.publication_request (
      id                    uuid CONSTRAINT pk_publication_request PRIMARY KEY,
      organization_id       uuid NOT NULL CONSTRAINT fk_publication_request_organization_id
                              REFERENCES app.organization (id),
      document_id           uuid NOT NULL,
      state                 app.publication_request_state NOT NULL DEFAULT 'draft',
      include_future_pages  boolean NOT NULL DEFAULT true,
      requested_by          uuid NOT NULL CONSTRAINT fk_publication_request_requested_by
                              REFERENCES app.app_user (id),
      requested_at          timestamptz NOT NULL DEFAULT now(),
      public_title          text NOT NULL,
      public_description    text,
      download_terms        text NOT NULL DEFAULT 'view_only',
      license               text,
      expires_at            timestamptz,
      updated_at            timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_publication_request_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT uq_publication_request_id_org UNIQUE (id, organization_id),
      CONSTRAINT ck_publication_request_download_terms
        CHECK (download_terms IN ('view_only', 'download_allowed'))
    )
    """,
    "CREATE INDEX ix_publication_request_org_doc"
    " ON app.publication_request (organization_id, document_id, state)",
    "CREATE INDEX ix_publication_request_document ON app.publication_request"
    " (document_id, organization_id)",
    "CREATE INDEX ix_publication_request_requested_by ON app.publication_request (requested_by)",
    """
    CREATE TABLE app.publication_scope_item (
      id               uuid CONSTRAINT pk_publication_scope_item PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_publication_scope_item_organization_id
                         REFERENCES app.organization (id),
      request_id       uuid NOT NULL,
      item_type        app.scope_item_type NOT NULL,
      document_id      uuid,
      page_id          uuid,
      block_id         uuid,
      excluded         boolean NOT NULL DEFAULT false,
      CONSTRAINT fk_publication_scope_item_request FOREIGN KEY (request_id, organization_id)
        REFERENCES app.publication_request (id, organization_id),
      CONSTRAINT fk_publication_scope_item_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT fk_publication_scope_item_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT fk_publication_scope_item_block FOREIGN KEY (block_id, organization_id)
        REFERENCES app.block (id, organization_id),
      CONSTRAINT ck_scope_item_target CHECK (
            (item_type = 'document' AND document_id IS NOT NULL AND page_id IS NULL
               AND block_id IS NULL)
         OR (item_type = 'page' AND page_id IS NOT NULL AND block_id IS NULL)
         OR (item_type = 'block' AND block_id IS NOT NULL))
    )
    """,
    "CREATE INDEX ix_scope_item_request ON app.publication_scope_item (request_id)",
    "CREATE INDEX ix_scope_item_document ON app.publication_scope_item (document_id)"
    " WHERE document_id IS NOT NULL",
    "CREATE INDEX ix_scope_item_page ON app.publication_scope_item (page_id)"
    " WHERE page_id IS NOT NULL",
    "CREATE INDEX ix_scope_item_block ON app.publication_scope_item (block_id)"
    " WHERE block_id IS NOT NULL",
    """
    CREATE TABLE app.publication_authorization (
      id                    uuid CONSTRAINT pk_publication_authorization PRIMARY KEY,
      organization_id       uuid NOT NULL CONSTRAINT fk_publication_authorization_organization_id
                              REFERENCES app.organization (id),
      request_id            uuid NOT NULL,
      authorized_by         uuid NOT NULL CONSTRAINT fk_publication_authorization_authorized_by
                              REFERENCES app.app_user (id),
      authorized_role       text NOT NULL CONSTRAINT fk_publication_authorization_authorized_role
                              REFERENCES app.role (code),
      authorized_at         timestamptz NOT NULL DEFAULT now(),
      declaration_version   text NOT NULL,
      declaration_accepted  boolean NOT NULL,
      CONSTRAINT fk_publication_authorization_request FOREIGN KEY (request_id, organization_id)
        REFERENCES app.publication_request (id, organization_id),
      CONSTRAINT ck_publication_authorization_accepted CHECK (declaration_accepted)
    )
    """,
    "CREATE INDEX ix_publication_authorization_request"
    " ON app.publication_authorization (request_id)",
    "CREATE INDEX ix_publication_authorization_authorized_by"
    " ON app.publication_authorization (authorized_by)",
    "CREATE INDEX ix_publication_authorization_authorized_role"
    " ON app.publication_authorization (authorized_role)",
    """
    CREATE TABLE app.publication_policy (
      id                    uuid CONSTRAINT pk_publication_policy PRIMARY KEY,
      code                  text NOT NULL,
      version               integer NOT NULL,
      organization_id       uuid CONSTRAINT fk_publication_policy_organization_id
                              REFERENCES app.organization (id),
      name_fr               text NOT NULL,
      family                text NOT NULL,
      severity              app.check_severity NOT NULL,
      rejects_definitively  boolean NOT NULL DEFAULT false,
      is_active             boolean NOT NULL DEFAULT true,
      parameters            jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at            timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT ck_publication_policy_version CHECK (version >= 1),
      CONSTRAINT ck_publication_policy_family CHECK (family IN ('integrity', 'scope', 'security',
        'privacy', 'hidden_metadata', 'quality', 'identification', 'consent', 'sources'))
    )
    """,
    # DB-16: a primary key cannot hold a NULL column, hence two partial unique indexes.
    "CREATE UNIQUE INDEX uq_publication_policy_global ON app.publication_policy (code, version)"
    " WHERE organization_id IS NULL",
    "CREATE UNIQUE INDEX uq_publication_policy_org"
    " ON app.publication_policy (organization_id, code, version)"
    " WHERE organization_id IS NOT NULL",
    *_seed(),
    """
    CREATE TABLE app.publication_check_run (
      id               uuid CONSTRAINT pk_publication_check_run PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_publication_check_run_organization_id
                         REFERENCES app.organization (id),
      request_id       uuid NOT NULL,
      page_id          uuid,
      started_at       timestamptz NOT NULL DEFAULT now(),
      finished_at      timestamptz,
      engine_version   text NOT NULL,
      overall_outcome  app.check_outcome,
      CONSTRAINT fk_publication_check_run_request FOREIGN KEY (request_id, organization_id)
        REFERENCES app.publication_request (id, organization_id),
      CONSTRAINT fk_publication_check_run_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT uq_publication_check_run_id_org UNIQUE (id, organization_id)
    )
    """,
    "CREATE INDEX ix_check_run_request ON app.publication_check_run"
    " (organization_id, request_id, started_at)",
    "CREATE INDEX ix_check_run_page ON app.publication_check_run (page_id, organization_id)"
    " WHERE page_id IS NOT NULL",
    """
    CREATE TABLE app.publication_check_result (
      id                uuid CONSTRAINT pk_publication_check_result PRIMARY KEY,
      organization_id   uuid NOT NULL CONSTRAINT fk_publication_check_result_organization_id
                          REFERENCES app.organization (id),
      run_id            uuid NOT NULL,
      policy_id         uuid NOT NULL CONSTRAINT fk_publication_check_result_policy_id
                          REFERENCES app.publication_policy (id),
      policy_code       text NOT NULL,
      policy_version    integer NOT NULL,
      target_type       text NOT NULL,
      target_id         uuid,
      outcome           app.check_outcome NOT NULL,
      severity          app.check_severity NOT NULL,
      details           jsonb NOT NULL DEFAULT '{}'::jsonb,
      evidence_file_id  uuid CONSTRAINT fk_publication_check_result_evidence_file_id
                          REFERENCES app.file_object (id),
      overridden_by     uuid CONSTRAINT fk_publication_check_result_overridden_by
                          REFERENCES app.app_user (id),
      overridden_at     timestamptz,
      override_reason   text,
      CONSTRAINT fk_publication_check_result_run FOREIGN KEY (run_id, organization_id)
        REFERENCES app.publication_check_run (id, organization_id),
      CONSTRAINT ck_check_result_target_type
        CHECK (target_type IN ('request', 'page', 'block', 'file')),
      CONSTRAINT ck_check_override_only_uncertain
        CHECK (overridden_by IS NULL OR outcome = 'uncertain'),
      CONSTRAINT ck_check_override_fields CHECK (
            (overridden_by IS NULL) = (overridden_at IS NULL)
        AND (overridden_by IS NULL) = (override_reason IS NULL))
    )
    """,
    "CREATE INDEX ix_check_result_run ON app.publication_check_result (run_id)",
    "CREATE INDEX ix_check_result_policy ON app.publication_check_result (policy_id)",
    "CREATE INDEX ix_check_result_evidence_file ON app.publication_check_result"
    " (evidence_file_id) WHERE evidence_file_id IS NOT NULL",
    "CREATE INDEX ix_check_result_overridden_by ON app.publication_check_result (overridden_by)"
    " WHERE overridden_by IS NOT NULL",
    *_rls("publication_request"),
    *_rls("publication_scope_item"),
    *_rls("publication_authorization"),
    *_rls("publication_check_run"),
    *_rls("publication_check_result"),
    # §4.4: the global rules are readable by every organisation; an organisation writes its own.
    "ALTER TABLE app.publication_policy ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.publication_policy FORCE ROW LEVEL SECURITY",
    "CREATE POLICY policy_read ON app.publication_policy FOR SELECT"
    " USING (organization_id IS NULL OR organization_id = app.current_org())",
    "CREATE POLICY policy_write ON app.publication_policy FOR ALL"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    """
    CREATE VIEW app.v_publication_run_ready WITH (security_invoker = true) AS
    SELECT r.id AS run_id, r.organization_id, r.request_id, r.page_id,
           bool_and(res.outcome = 'passed'
                    OR (res.outcome = 'uncertain' AND res.overridden_by IS NOT NULL))
             FILTER (WHERE res.severity = 'blocking') AS ready,
           bool_or(p.rejects_definitively AND res.outcome <> 'passed') AS rejected
    FROM app.publication_check_run r
    JOIN app.publication_check_result res ON res.run_id = r.id
    JOIN app.publication_policy p ON p.id = res.policy_id
    GROUP BY r.id, r.organization_id, r.request_id, r.page_id
    """,
    "GRANT SELECT, INSERT ON app.publication_request, app.publication_scope_item,"
    " app.publication_authorization, app.publication_policy, app.publication_check_run,"
    " app.publication_check_result TO app_rw",
    "GRANT UPDATE (state, include_future_pages, public_title, public_description, download_terms,"
    " license, expires_at, updated_at) ON app.publication_request TO app_rw",
    "GRANT UPDATE (finished_at, overall_outcome) ON app.publication_check_run TO app_rw",
    "GRANT UPDATE (overridden_by, overridden_at, override_reason)"
    " ON app.publication_check_result TO app_rw",
    "GRANT SELECT ON app.v_publication_run_ready TO app_rw",
)

DOWNGRADE = (
    "DROP VIEW app.v_publication_run_ready",
    "DROP TABLE app.publication_check_result",
    "DROP TABLE app.publication_check_run",
    "DROP TABLE app.publication_policy",
    "DROP TABLE app.publication_authorization",
    "DROP TABLE app.publication_scope_item",
    "DROP TABLE app.publication_request",
    "DROP TYPE app.check_severity",
    "DROP TYPE app.check_outcome",
    "DROP TYPE app.scope_item_type",
    "DROP TYPE app.publication_request_state",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
