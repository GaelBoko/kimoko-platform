"""Two organisations with one row in every tenant table (DATABASE_DESIGN.md §4, §22; INV-5).

`SEEDERS` holds, for each private table that carries `organization_id`, how to insert one row of
an organisation, in dependency order. `tests/security/test_rls_tenant_tables.py` fails when a
tenant table has no seeder: a migration that adds a tenant table adds its seeder here.

Identifiers are fixed (UUIDv5 of the table and the organisation): tests stay deterministic.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Final
from uuid import UUID, uuid5

import asyncpg

ORG_A: Final = UUID("0193a1b2-0000-7000-8000-0000000004a1")
ORG_B: Final = UUID("0193a1b2-0000-7000-8000-0000000004b1")
USERS: Final = {
    ORG_A: UUID("0193a1b2-0000-7000-8000-0000000004a2"),
    ORG_B: UUID("0193a1b2-0000-7000-8000-0000000004b2"),
}
_NAMESPACE: Final = UUID("0193a1b2-0000-7000-8000-000000000400")

# Tables without `organization_id`, readable across organisations by design (DATABASE_DESIGN.md
# §4.3). A new global table is a deliberate decision: add it here and to §4.3.
GLOBAL_TABLES: Final = frozenset(
    {
        "organization",
        "app_user",
        "role",
        "platform_role",
        "outbox_event",
        "processed_event",
        "idempotency_key",
        "source_type",
        "validation_transition_rule",
    }
)
# Global tables that still carry `organization_id`, without RLS by decision: the dispatcher
# serves every organisation and the rows hold identifiers only (DB-03). An idempotency key belongs
# to a user, whatever the organisation (E2.5): RLS `own_idempotency_key` instead.
UNSCOPED_TABLES: Final = frozenset({"outbox_event", "idempotency_key"})
# Read-only policies allowed next to `tenant_isolation` (H-25, ADR 0013), per table.
EXTRA_READ_POLICIES: Final = {
    "membership": frozenset({"own_membership"}),
    "membership_role": frozenset({"own_membership"}),
    "invitation": frozenset({"own_invitation"}),
}
# Policies that open rows WITHOUT organisation in the platform context only (DB-04), with their
# exact expression (USING = WITH CHECK). They never widen what an organisation sees.
_PLATFORM_CHAIN: Final = (
    "((organization_id IS NULL) AND"
    " (current_setting('app.platform_scope'::text, true) = 'on'::text))"
)
# RESTRICTIVE policies, with their exact expression per command (`r` SELECT, `w` UPDATE; USING =
# WITH CHECK when there is one). They only ever narrow what `tenant_isolation` lets through.
_RECIPIENT: Final = "((user_id = app.current_app_user()) OR (app.current_app_user() IS NULL))"
_CREATOR: Final = "((created_by = app.current_app_user()) OR (app.current_app_user() IS NULL))"
_REQUESTER: Final = "((requested_by = app.current_app_user()) OR (app.current_app_user() IS NULL))"
RESTRICTIVE_POLICIES: Final = {
    "notification": {
        "notification_recipient": ("r", _RECIPIENT),
        "notification_recipient_update": ("w", _RECIPIENT),
    },
    "upload": {
        "upload_creator": ("r", _CREATOR),
        "upload_creator_update": ("w", _CREATOR),
    },
    "document_export": {
        "document_export_requester": ("r", _REQUESTER),
        "document_export_requester_update": ("w", _REQUESTER),
    },
}
# Tables whose rows without organisation are *global reference rows*, readable by every
# organisation (DATABASE_DESIGN.md §4.4): no `tenant_isolation`, two exact policies instead. The
# global rows are seeded by the migration; an organisation writes only its own.
GLOBAL_ROW_POLICIES: Final = {
    "publication_policy": {
        "policy_read": (
            "r",
            "((organization_id IS NULL) OR (organization_id = app.current_org()))",
        ),
        "policy_write": ("*", "(organization_id = app.current_org())"),
    },
}
PLATFORM_ROW_POLICIES: Final = {
    "audit_log": {"platform_chain": _PLATFORM_CHAIN},
    "audit_verification": {"platform_chain": _PLATFORM_CHAIN},
}


def row_id(table: str, org: UUID) -> UUID:
    return uuid5(_NAMESPACE, f"{table}:{org}")


Seeder = Callable[[asyncpg.Connection, UUID], Awaitable[None]]


async def _membership(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)",
        row_id("membership", org),
        org,
        USERS[org],
    )


async def _membership_role(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
        " VALUES ($1, $2, 'author')",
        row_id("membership", org),
        org,
    )


async def _processing_register(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.processing_register"
        " (id, organization_id, name, purpose, legal_basis, data_categories, retention)"
        " VALUES ($1, $2, 'Comptes', 'Gestion des comptes', 'Intérêt légitime',"
        " ARRAY['identité'], '3 ans')",
        row_id("processing_register", org),
        org,
    )


async def _invitation(conn: asyncpg.Connection, org: UUID) -> None:
    # Addressed to the member of the same organisation: visible to them in the personal scope.
    await conn.execute(
        "INSERT INTO app.invitation (id, organization_id, email, subject, roles, expires_at)"
        " VALUES ($1, $2, $3, $4, ARRAY['author'], now() + interval '14 days')",
        row_id("invitation", org),
        org,
        f"rls-{org}@example.org",
        f"sub-rls-{org}",
    )


async def _audit_log(conn: asyncpg.Connection, org: UUID) -> None:
    # First entry of the organisation's chain; hashes are well-formed, not recomputed here.
    await conn.execute(
        "INSERT INTO app.audit_log (id, chain_id, seq, occurred_at, organization_id, actor_id,"
        " operation, object_type, object_id, prev_hash, entry_hash)"
        " VALUES ($1, $2, 1, now(), $3, $4, 'USER_PROVISIONED', 'app_user', $4,"
        " repeat('0', 64), repeat('a', 64))",
        row_id("audit_log", org),
        f"org:{org}",
        org,
        USERS[org],
    )


async def _audit_verification(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.audit_verification"
        " (id, organization_id, chain_id, kind, requested_by, requested_at)"
        " VALUES ($1, $2, $3, 'on_demand', $4, now())",
        row_id("audit_verification", org),
        org,
        f"org:{org}",
        USERS[org],
    )


async def _notification(conn: asyncpg.Connection, org: UUID) -> None:
    # Addressed to the member of the same organisation: visible to them (restrictive policy).
    await conn.execute(
        "INSERT INTO app.notification (id, organization_id, user_id, kind, object_type, object_id)"
        " VALUES ($1, $2, $3, 'rls_check', 'organization', $2)",
        row_id("notification", org),
        org,
        USERS[org],
    )


async def _file_object(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256) VALUES ($1, $2, 'working', $3, 'block_file', 'image/png', 3,"
        " repeat('b', 64))",
        row_id("file_object", org),
        org,
        f"{org}/rls-check",
    )


async def _organization_key(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.organization_key (organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, 'local/keys/rls-check:v1', '\\x01')",
        org,
    )


async def _upload(conn: asyncpg.Connection, org: UUID) -> None:
    # Created by the member of the same organisation: visible to them (restrictive policy).
    await conn.execute(
        "INSERT INTO app.upload (id, organization_id, purpose, filename, announced_media_type,"
        " announced_size, announced_sha256, s3_upload_id, working_key, part_size, expires_at,"
        " created_by) VALUES ($1, $2, 'block_file', 'a.png', 'image/png', 3, repeat('c', 64),"
        " 'rls', $3, 5242880, now() + interval '1 day', $4)",
        row_id("upload", org),
        org,
        f"{org}/rls-upload",
        USERS[org],
    )


async def _fixity_check(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.fixity_check (id, organization_id, file_object_id, copy_location, outcome)"
        " VALUES ($1, $2, $3, 'primary', 'ok')",
        row_id("fixity_check", org),
        org,
        row_id("file_object", org),
    )


async def _document(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'rls-check', 'RLS', $3, 'direct', $3)",
        row_id("document", org),
        org,
        USERS[org],
    )


async def _document_member(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.document_member (document_id, organization_id, user_id, role_code,"
        " invited_by) VALUES ($1, $2, $3, 'guest_contributor', $3)",
        row_id("document", org),
        org,
        USERS[org],
    )


async def _page(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 1, $4)",
        row_id("page", org),
        org,
        row_id("document", org),
        USERS[org],
    )


async def _block(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 1, 'text', '{}'::jsonb)",
        row_id("block", org),
        org,
        row_id("page", org),
    )


async def _source(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.source (id, organization_id, source_type_code, reference_text,"
        " created_by) VALUES ($1, $2, 'testimony', 'Témoignage fictif', $3)",
        row_id("source", org),
        org,
        USERS[org],
    )


async def _block_source(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        row_id("block", org),
        row_id("source", org),
        org,
    )


async def _status_change(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.status_change (id, organization_id, object_type, object_id, field,"
        " new_value, reason, changed_by) VALUES ($1, $2, 'block', $3, 'status',"
        " 'interpretation', 'RLS check', $4)",
        row_id("status_change", org),
        org,
        row_id("block", org),
        USERS[org],
    )


async def _consent(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.consent (id, organization_id, page_id, subject_kind, subject_label_enc,"
        " consent_type, scope, declared_by) VALUES ($1, $2, $3, 'person', '\\x01',"
        " 'image_rights', 'archive_only', $4)",
        row_id("consent", org),
        org,
        row_id("page", org),
        USERS[org],
    )


async def _page_seal(conn: asyncpg.Connection, org: UUID) -> None:
    # A sealed page of its own: archived the way the service will (counter first, then the page,
    # then the seal), which stays valid once the immutability triggers of E5.5 exist.
    page, archive, manifest = (row_id(n, org) for n in ("sealed_page", "archive_file", "manifest"))
    for file_id, role, name in ((archive, "archival_rendition", "a"), (manifest, "manifest", "m")):
        await conn.execute(
            "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
            " media_type, size_bytes, sha256, encryption) VALUES ($1, $2, 'archive', $3, $4,"
            " 'application/pdf', 3, repeat('d', 64), 'page_dek')",
            file_id,
            org,
            f"{org}/rls-{name}",
            role,
        )
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 2, $4)",
        page,
        org,
        row_id("document", org),
        USERS[org],
    )
    await conn.execute(  # a block, for the recognised text (`_page_text`)
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 1, 'text', '{}'::jsonb)",
        row_id("text_block", org),
        org,
        page,
    )
    await conn.execute(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1",
        row_id("document", org),
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = 1, draft_position = NULL,"
        " sealed_hash = repeat('e', 64), archived_at = now(), archived_by = $2,"
        " archival_file_id = $3 WHERE id = $1",
        page,
        USERS[org],
        archive,
    )
    await conn.execute(
        "INSERT INTO app.page_seal (page_id, organization_id, manifest_file_id, manifest_sha256,"
        " sealed_at, sealed_by, audit_entry_id)"
        " VALUES ($1, $2, $3, repeat('e', 64), now(), $4, $5)",
        page,
        org,
        manifest,
        USERS[org],
        row_id("seal_audit", org),
    )


async def _page_key(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/rls-check:v1', '\\x01')",
        row_id("page", org),
        org,
    )


async def _page_withdrawal(conn: asyncpg.Connection, org: UUID) -> None:
    # A withdrawal request on the sealed page (see `_page_seal`): archived pages only (H-02).
    await conn.execute(
        "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
        " public_notice, requested_by) VALUES ($1, $2, $3, 'personal_data', 'rls reason text',"
        " 'rls public notice', $4)",
        row_id("page_withdrawal", org),
        org,
        row_id("sealed_page", org),
        USERS[org],
    )


async def _document_export(conn: asyncpg.Connection, org: UUID) -> None:
    # Requested by the member of the same organisation: visible to them (restrictive policy).
    await conn.execute(
        "INSERT INTO app.document_export (id, organization_id, document_id, requested_by)"
        " VALUES ($1, $2, $3, $4)",
        row_id("document_export", org),
        org,
        row_id("document", org),
        USERS[org],
    )


async def _page_text(conn: asyncpg.Connection, org: UUID) -> None:
    # The recognised text of the block of the sealed page (see `_page_seal`).
    await conn.execute(
        "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine,"
        " engine_version, plain_text) VALUES ($1, $2, $3, $4, 'native-text', '1', 'Texte fictif')",
        row_id("page_text", org),
        org,
        row_id("sealed_page", org),
        row_id("text_block", org),
    )


async def _block_derivative(conn: asyncpg.Connection, org: UUID) -> None:
    # The thumbnail of the block of the sealed page, a file of the bucket `derivatives`.
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, 'derivatives', $3, 'thumbnail',"
        " 'image/webp', 3, repeat('d', 64), 'clean')",
        row_id("derivative_file", org),
        org,
        f"{org}/rls-derivative",
    )
    await conn.execute(
        "INSERT INTO app.block_derivative (id, organization_id, page_id, block_id, kind, file_id,"
        " source_sha256, engine, engine_version)"
        " VALUES ($1, $2, $3, $4, 'thumbnail', $5, repeat('e', 64), 'pillow', '1')",
        row_id("block_derivative", org),
        org,
        row_id("sealed_page", org),
        row_id("text_block", org),
        row_id("derivative_file", org),
    )


async def _imported_file(conn: asyncpg.Connection, org: UUID) -> None:
    # An import that has just been uploaded, on the document of the organisation.
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, 'working', $3, 'import_original',"
        " 'application/pdf', 3, repeat('1', 64), 'clean')",
        row_id("import_original", org),
        org,
        f"{org}/rls-import-original",
    )
    await conn.execute(
        "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
        " original_format, created_by) VALUES ($1, $2, $3, $4, 'application/pdf', $5)",
        row_id("imported_file", org),
        org,
        row_id("document", org),
        row_id("import_original", org),
        USERS[org],
    )


async def _import_page_preview(conn: asyncpg.Connection, org: UUID) -> None:
    # A preview is made while the import is converting: the seeded import goes that far.
    for state in ("scanning", "converting"):
        await conn.execute(
            "UPDATE app.imported_file SET state = $2 WHERE id = $1",
            row_id("imported_file", org),
            state,
        )
    for name, role in (("import_rendition", "import_rendition"), ("import_preview", "thumbnail")):
        await conn.execute(
            "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
            " media_type, size_bytes, sha256, scan_state) VALUES ($1, $2, 'derivatives', $3, $4,"
            " 'application/pdf', 3, repeat('2', 64), 'clean')",
            row_id(name, org),
            org,
            f"{org}/rls-{name}",
            role,
        )
    await conn.execute(
        "INSERT INTO app.import_page_preview (imported_file_id, organization_id, page_index,"
        " rendition_file_id, preview_file_id) VALUES ($1, $2, 1, $3, $4)",
        row_id("imported_file", org),
        org,
        row_id("import_rendition", org),
        row_id("import_preview", org),
    )


async def _publication_request(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_request (id, organization_id, document_id, requested_by,"
        " public_title) VALUES ($1, $2, $3, $4, 'Publication fictive')",
        row_id("publication_request", org),
        org,
        row_id("document", org),
        USERS[org],
    )


async def _publication_scope_item(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_scope_item (id, organization_id, request_id, item_type,"
        " document_id) VALUES ($1, $2, $3, 'document', $4)",
        row_id("publication_scope_item", org),
        org,
        row_id("publication_request", org),
        row_id("document", org),
    )


async def _publication_authorization(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_authorization (id, organization_id, request_id,"
        " authorized_by, authorized_role, declaration_version, declaration_accepted)"
        " VALUES ($1, $2, $3, $4, 'author', '2026-11', true)",
        row_id("publication_authorization", org),
        org,
        row_id("publication_request", org),
        USERS[org],
    )


async def _publication_policy(conn: asyncpg.Connection, org: UUID) -> None:
    # A rule of the organisation; the global rules come with the migration (DB-16).
    await conn.execute(
        "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
        " severity) VALUES ($1, 'quality.legibility', 2, $2, 'Lisibilité', 'quality', 'warning')",
        row_id("publication_policy", org),
        org,
    )


async def _publication_check_run(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_check_run (id, organization_id, request_id, engine_version)"
        " VALUES ($1, $2, $3, '1.0.0')",
        row_id("publication_check_run", org),
        org,
        row_id("publication_request", org),
    )


async def _publication_check_result(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_check_result (id, organization_id, run_id, policy_id,"
        " policy_code, policy_version, target_type, outcome, severity)"
        " SELECT $1, $2, $3, id, code, version, 'request', 'passed', severity"
        " FROM app.publication_policy"
        " WHERE code = 'integrity.archived' AND organization_id IS NULL",
        row_id("publication_check_result", org),
        org,
        row_id("publication_check_run", org),
    )


async def _publication(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication (id, organization_id, request_id, document_id, public_slug,"
        " published_at, download_terms) VALUES ($1, $2, $3, $4, 'fictive', now(), 'view_only')",
        row_id("publication", org),
        org,
        row_id("publication_request", org),
        row_id("document", org),
    )


async def _publication_page(conn: asyncpg.Connection, org: UUID) -> None:
    # The sealed page of `_page_seal` (number 1), published whole (E11.2a).
    await conn.execute(
        "INSERT INTO app.publication_page (id, organization_id, publication_id, source_page_id,"
        " public_number, included_block_ids, is_full_page, public_sha256, published_at)"
        " VALUES ($1, $2, $3, $4, 1, '{}', true, repeat('f', 64), now())",
        row_id("publication_page", org),
        org,
        row_id("publication", org),
        row_id("sealed_page", org),
    )


async def _public_representation(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.public_representation (id, organization_id, publication_page_id, kind,"
        " public_object_key, sha256, format, cleaning_policy_version)"
        " VALUES ($1, $2, $3, 'public_copy', $4, repeat('f', 64), 'pdf', 1)",
        row_id("public_representation", org),
        org,
        row_id("publication_page", org),
        f"{org}/rls-public-copy",
    )


async def _publication_history(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.publication_history (id, organization_id, request_id, publication_id,"
        " event, actor_id) VALUES ($1, $2, $3, $4, 'PUBLISHED', $5)",
        row_id("publication_history", org),
        org,
        row_id("publication_request", org),
        row_id("publication", org),
        USERS[org],
    )


async def _publication_report(conn: asyncpg.Connection, org: UUID) -> None:
    # A visitor's report filed by the publisher (E12.2a); its contact is sealed in real use.
    await conn.execute(
        "INSERT INTO app.publication_report (id, organization_id, publication_id, reason,"
        " created_at) VALUES ($1, $2, $3, 'error', now())",
        row_id("publication_report", org),
        org,
        row_id("publication", org),
    )


SEEDERS: Final[dict[str, Seeder]] = {
    "membership": _membership,
    "membership_role": _membership_role,
    "processing_register": _processing_register,
    "invitation": _invitation,
    "audit_log": _audit_log,
    "audit_verification": _audit_verification,
    "notification": _notification,
    "file_object": _file_object,
    "fixity_check": _fixity_check,
    "organization_key": _organization_key,
    "upload": _upload,
    "document": _document,
    "document_member": _document_member,
    "page": _page,
    "block": _block,
    "source": _source,
    "block_source": _block_source,
    "status_change": _status_change,
    "consent": _consent,
    "page_seal": _page_seal,
    "page_key": _page_key,
    "page_withdrawal": _page_withdrawal,
    "document_export": _document_export,
    "page_text": _page_text,
    "block_derivative": _block_derivative,
    "imported_file": _imported_file,
    "import_page_preview": _import_page_preview,
    "publication_request": _publication_request,
    "publication_scope_item": _publication_scope_item,
    "publication_authorization": _publication_authorization,
    "publication_policy": _publication_policy,
    "publication_check_run": _publication_check_run,
    "publication_check_result": _publication_check_result,
    "publication": _publication,
    "publication_page": _publication_page,
    "public_representation": _public_representation,
    "publication_history": _publication_history,
    "publication_report": _publication_report,
}


async def set_scope(
    conn: asyncpg.Connection,
    *,
    org: UUID | None = None,
    user: UUID | None = None,
    platform: bool = False,
    personal: bool = False,
) -> None:
    """Same variables as `UnitOfWork`, transaction-local."""
    await conn.execute(
        "SELECT set_config('app.current_org_id', $1, true),"
        " set_config('app.current_user_id', $2, true),"
        " set_config('app.platform_scope', $3, true),"
        " set_config('app.user_scope', $4, true)",
        "" if org is None else str(org),
        "" if user is None else str(user),
        "on" if platform else "",
        "on" if personal else "",
    )


async def tenant_tables(conn: asyncpg.Connection) -> set[str]:
    """Tables of schema `app` that carry `organization_id`, from the catalogue (DB-03 aside)."""
    rows = await conn.fetch(
        "SELECT c.relname FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'organization_id'"
        "   AND NOT a.attisdropped"
        " WHERE n.nspname = 'app' AND c.relkind IN ('r', 'p')"
    )
    return {row[0] for row in rows} - UNSCOPED_TABLES


async def seed_two_organizations(conn: asyncpg.Connection) -> None:
    """Organisations A and B, one member each, one row per tenant table and organisation.

    Run as `app_rw` inside a transaction that the caller rolls back.
    """
    await conn.execute(
        "INSERT INTO app.organization (id, slug, name, hosting_country)"
        " VALUES ($1, 'rls-a', 'Organisation A', 'CG'), ($2, 'rls-b', 'Organisation B', 'CD')",
        ORG_A,
        ORG_B,
    )
    for org, user in USERS.items():
        await conn.execute(
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
            " VALUES ($1, $2, 'Membre fictif', $3)",
            user,
            f"sub-rls-{org}",
            f"rls-{org}@example.org",
        )
    for org in USERS:
        await set_scope(conn, org=org)
        for seeder in SEEDERS.values():
            await seeder(conn, org)
    await set_scope(conn)
