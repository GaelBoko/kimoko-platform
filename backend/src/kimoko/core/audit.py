"""Business journal: `AuditLog.append`, chained by hashes, in the caller's transaction (R20, INV-6).

References: DATABASE_DESIGN.md §13.1; SECURITY_MODEL.md §11; DOMAIN_MODEL.md §12;
ARCHITECTURE.md §7, §9.1.

- One chain per organisation (`org:<uuid>`) and the `platform` chain; the chain is the one of the
  `UnitOfWork` scope, so an entry is always written where the operation happened.
- `pg_advisory_xact_lock(hashtext('audit:' || chain_id))` serialises the writers of a chain until
  COMMIT or ROLLBACK: `seq` = last `seq` + 1 has no gap and no duplicate, and a rolled-back
  operation leaves no entry.
- `occurred_at` is read after the lock: it never goes backwards within a chain (one clock).
- `entry_hash = SHA-256(prev_hash || canonical_json(payload))`, payload of `entry_payload`, JSON
  canonical RFC 8785 (`core.hashing`); `prev_hash` of the first entry is 64 zeros.
- `details` carry identifiers, codes and states only: never content nor personal data. Keys that
  the technical-log filter forbids (SEC-06) are refused, as are floats.
- `verify_chain` (pure) recomputes a chain in `seq` order and names the first broken `seq`;
  `AuditChainVerifier` reads one chain in its own scope (one transaction per organisation,
  DATABASE_DESIGN.md §4.5) and journals `AUDIT_CHAIN_VERIFIED` in that chain afterwards (E2.2a).
- `entries_query` / `read_entries` list the entries of one organisation, newest first; the caller
  restricts the query with `AccessPolicy.filter_query` before running it (E13.1a, INV-4).

The journal table belongs to `core.audit` (ARCHITECTURE.md §6.1): its SQL lives here.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Final, Self
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    Row,
    Select,
    String,
    Uuid,
    column,
    select,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.hashing import JsonValue, canonical_json, sha256_hex
from kimoko.core.observability import is_forbidden_key
from kimoko.core.tenancy import TenantContext

ZERO_HASH: Final = "0" * 64
PLATFORM_CHAIN: Final = "platform"

_SYSTEM_ACTOR: Final = re.compile(r"^system:[a-z][a-z0-9_-]*$")
_OBJECT_TYPE: Final = re.compile(r"^[a-z][a-z0-9_]*$")
_DETAIL_KEY: Final = re.compile(r"^[a-z][a-z0-9_]*$")
_MAX_DETAILS_BYTES: Final = 4096


class AuditOperation(StrEnum):
    """Catalogue of the journalled operations of phase 1 (DOMAIN_MODEL.md §12, DOM-13)."""

    # Identity
    ORGANIZATION_CREATED = "ORGANIZATION_CREATED"  # the canary organisation (E11.8, SEC-19)
    USER_INVITED = "USER_INVITED"
    USER_PROVISIONED = "USER_PROVISIONED"
    USER_PROFILE_UPDATED = "USER_PROFILE_UPDATED"
    ROLE_GRANTED = "ROLE_GRANTED"
    ROLE_REVOKED = "ROLE_REVOKED"
    MEMBERSHIP_REVOKED = "MEMBERSHIP_REVOKED"
    INVITATION_ACCEPTED = "INVITATION_ACCEPTED"
    GUEST_INVITED = "GUEST_INVITED"
    GUEST_REVOKED = "GUEST_REVOKED"
    # Documents
    DOCUMENT_CREATED = "DOCUMENT_CREATED"
    DOCUMENT_UPDATED = "DOCUMENT_UPDATED"
    DOCUMENT_SEALED = "DOCUMENT_SEALED"
    # Pages
    PAGE_CREATED = "PAGE_CREATED"
    PAGE_DRAFT_UPDATED = "PAGE_DRAFT_UPDATED"
    PAGE_REORDERED = "PAGE_REORDERED"
    PAGE_DELETED_DRAFT = "PAGE_DELETED_DRAFT"
    PAGE_ARCHIVED = "PAGE_ARCHIVED"
    PAGE_ERRATUM_ADDED = "PAGE_ERRATUM_ADDED"
    PAGE_TEXT_RECORDED = "PAGE_TEXT_RECORDED"
    PAGE_DERIVATIVE_RECORDED = "PAGE_DERIVATIVE_RECORDED"
    PAGE_RECOGNITION_REQUESTED = "PAGE_RECOGNITION_REQUESTED"
    # Page withdrawal
    PAGE_WITHDRAWAL_REQUESTED = "PAGE_WITHDRAWAL_REQUESTED"
    PAGE_WITHDRAWAL_APPROVED = "PAGE_WITHDRAWAL_APPROVED"
    PAGE_WITHDRAWAL_CANCELLED = "PAGE_WITHDRAWAL_CANCELLED"
    PAGE_WITHDRAWN = "PAGE_WITHDRAWN"
    PAGE_CRYPTO_SHREDDED = "PAGE_CRYPTO_SHREDDED"
    # What was derived from a page whose key is erased is deleted (E12.4c, decision A)
    PAGE_DERIVATIVES_ERASED = "PAGE_DERIVATIVES_ERASED"
    PAGE_QUARANTINE_READ = "PAGE_QUARANTINE_READ"  # an approver reads a withdrawn page (E12.4b3)
    # Import
    IMPORT_UPLOADED = "IMPORT_UPLOADED"
    IMPORT_CONVERTED = "IMPORT_CONVERTED"
    IMPORT_CONVERSION_FAILED = "IMPORT_CONVERSION_FAILED"
    IMPORT_PAGE_EDITED = "IMPORT_PAGE_EDITED"
    IMPORT_PAGE_REVIEWED = "IMPORT_PAGE_REVIEWED"
    IMPORT_ACCEPTED = "IMPORT_ACCEPTED"
    IMPORT_ACCEPT_FAILED = "IMPORT_ACCEPT_FAILED"
    IMPORT_REJECTED = "IMPORT_REJECTED"
    # Provenance
    SOURCE_CREATED = "SOURCE_CREATED"
    SOURCE_TYPE_CONFIRMED = "SOURCE_TYPE_CONFIRMED"
    STATUS_CHANGED = "STATUS_CHANGED"
    CONSENT_RECORDED = "CONSENT_RECORDED"
    CONSENT_REVOKED = "CONSENT_REVOKED"
    CONSENT_DELETED_DRAFT = "CONSENT_DELETED_DRAFT"
    # Publication
    PUBLICATION_REQUESTED = "PUBLICATION_REQUESTED"
    PUBLICATION_SUBMITTED = "PUBLICATION_SUBMITTED"
    PUBLICATION_CANCELLED = "PUBLICATION_CANCELLED"
    PUBLICATION_AUTHORIZED = "PUBLICATION_AUTHORIZED"
    PUBLICATION_CHECKED = "PUBLICATION_CHECKED"
    PUBLICATION_CHECK_OVERRIDDEN = "PUBLICATION_CHECK_OVERRIDDEN"
    PUBLICATION_PUBLISHED = "PUBLICATION_PUBLISHED"
    PUBLICATION_PAGE_ADDED = "PUBLICATION_PAGE_ADDED"
    PUBLICATION_PAGE_REMOVED = "PUBLICATION_PAGE_REMOVED"  # a revoked consent (E12.3, ADR 0087)
    PUBLICATION_UPDATED = "PUBLICATION_UPDATED"  # options changed online (E12.1c2, ADR 0085)
    PUBLICATION_SUSPENDED = "PUBLICATION_SUSPENDED"
    PUBLICATION_RESUMED = "PUBLICATION_RESUMED"
    PUBLICATION_WITHDRAWN = "PUBLICATION_WITHDRAWN"
    PUBLICATION_EXPIRED = "PUBLICATION_EXPIRED"
    PUBLICATION_REPORTED = "PUBLICATION_REPORTED"  # a visitor's report filed (E12.2a, ADR 0086)
    PUBLICATION_REPORT_HANDLED = "PUBLICATION_REPORT_HANDLED"
    PUBLIC_ZONE_REBUILT = "PUBLIC_ZONE_REBUILT"  # `publisher rebuild` (E11.3c, ADR 0073)
    # Access and integrity
    FILE_ACCESSED = "FILE_ACCESSED"
    FIXITY_CHECKED = "FIXITY_CHECKED"
    FIXITY_FAILED = "FIXITY_FAILED"
    ORPHAN_PURGED = "ORPHAN_PURGED"
    WORKING_FILE_PURGED = "WORKING_FILE_PURGED"
    EXPORT_CREATED = "EXPORT_CREATED"
    EXPORT_FAILED = "EXPORT_FAILED"  # E13.4b: the package failed its checks (INV-11)
    EXPORT_EXPIRED = "EXPORT_EXPIRED"  # E13.4b2: past its time, the package is purged
    EXPORT_REVOKED = "EXPORT_REVOKED"  # E13.4b2: a page of the document was withdrawn (H-02)
    AUDIT_CHAIN_VERIFIED = "AUDIT_CHAIN_VERIFIED"
    # Settings
    ORG_SETTINGS_UPDATED = "ORG_SETTINGS_UPDATED"
    POLICY_UPDATED = "POLICY_UPDATED"
    PROCESSING_REGISTER_UPDATED = "PROCESSING_REGISTER_UPDATED"


class InvalidAuditEntryError(ValueError):
    """An entry the journal refuses: a defect in the calling code, never a user error."""


@dataclass(frozen=True, slots=True)
class AuditActor:
    """Who performed the operation: a user (with the roles of its context) or a system actor."""

    user_id: UUID | None = None
    roles: frozenset[str] = field(default_factory=frozenset)
    system: str | None = None

    def __post_init__(self) -> None:
        if (self.user_id is None) == (self.system is None):
            raise InvalidAuditEntryError("An actor is either a user or a system actor")
        if self.system is not None and (self.roles or not _SYSTEM_ACTOR.fullmatch(self.system)):
            raise InvalidAuditEntryError("A system actor is `system:<name>`, without roles")

    @classmethod
    def of(cls, context: TenantContext) -> Self:
        if context.system_actor is not None:
            return cls(system=context.system_actor)
        return cls(user_id=context.user_id, roles=context.roles)

    @classmethod
    def user(cls, user_id: UUID, roles: Iterable[str] = ()) -> Self:
        return cls(user_id=user_id, roles=frozenset(roles))

    @classmethod
    def system_actor(cls, name: str) -> Self:
        return cls(system=name)

    @property
    def role(self) -> str | None:
        """`actor_role`: the roles of the context, sorted, comma-separated (validated, E2)."""
        return ",".join(sorted(self.roles)) or None


@dataclass(frozen=True, slots=True)
class AuditRecord:
    """The hashed fields of an entry, as stored."""

    seq: int
    occurred_at: datetime
    organization_id: UUID | None
    actor_id: UUID | None
    actor_role: str | None
    actor_system: str | None
    operation: str
    object_type: str
    object_id: UUID | None
    details: Mapping[str, JsonValue]


@dataclass(frozen=True, slots=True)
class AuditEntry:
    id: UUID
    chain_id: str
    seq: int
    occurred_at: datetime
    prev_hash: str
    entry_hash: str


def chain_id_for(organization_id: UUID | None) -> str:
    return PLATFORM_CHAIN if organization_id is None else f"org:{organization_id}"


def format_instant(instant: datetime) -> str:
    """ISO 8601 UTC with microseconds, the form hashed for `occurred_at`."""
    if instant.tzinfo is None:
        raise InvalidAuditEntryError("Journal instants are timezone-aware")
    return instant.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _uuid(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def entry_payload(record: AuditRecord) -> dict[str, JsonValue]:
    """The object hashed after `prev_hash` (DATABASE_DESIGN.md §13.1)."""
    return {
        "seq": record.seq,
        "occurred_at": format_instant(record.occurred_at),
        "organization_id": _uuid(record.organization_id),
        "actor_id": _uuid(record.actor_id),
        "actor_role": record.actor_role,
        "actor_system": record.actor_system,
        "operation": record.operation,
        "object_type": record.object_type,
        "object_id": _uuid(record.object_id),
        "details": record.details,
    }


def entry_hash(prev_hash: str, record: AuditRecord) -> str:
    """`SHA-256(prev_hash || canonical_json(payload))`, `prev_hash` as its 64 ASCII characters."""
    return sha256_hex(prev_hash.encode("ascii") + canonical_json(entry_payload(record)))


def check_details(details: Mapping[str, JsonValue], max_bytes: int = _MAX_DETAILS_BYTES) -> None:
    """Refuse what must never enter the journal (SECURITY_MODEL.md §11), nor an event payload
    (`core.events`, with its own size limit): identifiers, codes and states only."""

    def walk(value: JsonValue, path: str) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                if not _DETAIL_KEY.fullmatch(key) or is_forbidden_key(key):
                    raise InvalidAuditEntryError(f"detail key not allowed: {path}{key}")
                walk(item, f"{path}{key}.")
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item, path)

    walk(details, "")
    if len(canonical_json(details)) > max_bytes:
        raise InvalidAuditEntryError("details are identifiers and codes: too large")


_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('audit:' || :chain))")
_LAST = text(
    "SELECT seq, entry_hash FROM app.audit_log WHERE chain_id = :chain ORDER BY seq DESC LIMIT 1"
)
_INSERT = text(
    "INSERT INTO app.audit_log (id, chain_id, seq, occurred_at, organization_id, actor_id,"
    " actor_role, actor_system, operation, object_type, object_id, details, prev_hash,"
    " entry_hash) VALUES (:id, :chain, :seq, :occurred_at, :organization_id, :actor_id,"
    " :actor_role, :actor_system, :operation, :object_type, :object_id,"
    " CAST(:details AS jsonb), :prev_hash, :entry_hash)"
)


class AuditLog:
    """Writes journal entries in the transaction of a `UnitOfWork` (stateless, injectable)."""

    async def append(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        operation: AuditOperation,
        object_type: str,
        object_id: UUID | None,
        details: Mapping[str, JsonValue] | None = None,
    ) -> AuditEntry:
        scope = uow.scope
        if scope.personal:
            raise InvalidAuditEntryError(
                "No journal chain in the personal scope: open the organisation's transaction"
            )
        if actor.user_id is not None and scope.user_id not in (None, actor.user_id):
            raise InvalidAuditEntryError("The actor is not the user of the transaction")
        if not _OBJECT_TYPE.fullmatch(object_type):
            raise InvalidAuditEntryError("object_type is a snake_case table or concept name")
        operation = AuditOperation(operation)
        details = dict(details or {})
        check_details(details)

        session = uow.session
        chain = chain_id_for(scope.organization_id)
        await session.execute(_LOCK, {"chain": chain})
        last = (await session.execute(_LAST, {"chain": chain})).one_or_none()
        prev_hash = ZERO_HASH if last is None else str(last.entry_hash)
        record = AuditRecord(
            seq=1 if last is None else int(last.seq) + 1,
            occurred_at=clock.now(),
            organization_id=scope.organization_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            actor_system=actor.system,
            operation=operation.value,
            object_type=object_type,
            object_id=object_id,
            details=details,
        )
        entry = AuditEntry(
            id=ids.new_id(),
            chain_id=chain,
            seq=record.seq,
            occurred_at=record.occurred_at,
            prev_hash=prev_hash,
            entry_hash=entry_hash(prev_hash, record),
        )
        await session.execute(
            _INSERT,
            {
                "id": entry.id,
                "chain": chain,
                "seq": entry.seq,
                "occurred_at": record.occurred_at,
                "organization_id": record.organization_id,
                "actor_id": record.actor_id,
                "actor_role": record.actor_role,
                "actor_system": record.actor_system,
                "operation": record.operation,
                "object_type": object_type,
                "object_id": object_id,
                "details": json.dumps(details, ensure_ascii=False),
                "prev_hash": prev_hash,
                "entry_hash": entry.entry_hash,
            },
        )
        return entry


# --- Verification (E2.2a) --------------------------------------------------------------------

VERIFIER_ACTOR: Final = "system:audit-verify"
_BATCH: Final = 1000


class ChainBreak(StrEnum):
    """Why a chain is broken, at the first `seq` where it is."""

    SEQ_GAP = "seq_gap"  # an entry is missing (or out of order): `broken_seq` is the expected one
    PREV_HASH_MISMATCH = "prev_hash_mismatch"  # the entry does not follow the previous hash
    ENTRY_HASH_MISMATCH = "entry_hash_mismatch"  # the stored fields are not the hashed ones


@dataclass(frozen=True, slots=True)
class StoredEntry:
    """An entry as read back: the hashed fields and the two stored hashes."""

    record: AuditRecord
    prev_hash: str
    entry_hash: str


@dataclass(frozen=True, slots=True)
class ChainVerification:
    chain_id: str
    entries_checked: int  # entries found valid, before the break if any
    last_seq: int  # last valid `seq` (0: none)
    last_hash: str  # `entry_hash` of the last valid entry (ZERO_HASH: none)
    broken_seq: int | None = None
    reason: ChainBreak | None = None

    @property
    def valid(self) -> bool:
        return self.reason is None

    def details(self) -> dict[str, JsonValue]:
        """`details` of `AUDIT_CHAIN_VERIFIED`: counts and codes only."""
        details: dict[str, JsonValue] = {
            "result": "valid" if self.valid else "broken",
            "entries_checked": self.entries_checked,
            "last_seq": self.last_seq,
        }
        if self.reason is not None:
            details["broken_seq"] = self.broken_seq
            details["reason"] = self.reason.value
        return details


class ChainVerifier:
    """Incremental check of one chain, fed in `seq` order; stops at the first break."""

    def __init__(self, chain_id: str) -> None:
        self.chain_id = chain_id
        self._count = 0
        self._last_seq = 0
        self._last_hash = ZERO_HASH
        self._break: tuple[int, ChainBreak] | None = None

    @property
    def broken(self) -> bool:
        return self._break is not None

    def feed(self, entry: StoredEntry) -> bool:
        """Check the next entry; False once the chain is broken (later entries are ignored)."""
        if self._break is not None:
            return False
        expected = self._last_seq + 1
        if entry.record.seq != expected:
            self._break = (expected, ChainBreak.SEQ_GAP)
        elif entry.prev_hash != self._last_hash:
            self._break = (expected, ChainBreak.PREV_HASH_MISMATCH)
        elif entry.entry_hash != entry_hash(entry.prev_hash, entry.record):
            self._break = (expected, ChainBreak.ENTRY_HASH_MISMATCH)
        else:
            self._count += 1
            self._last_seq = expected
            self._last_hash = entry.entry_hash
            return True
        return False

    def result(self) -> ChainVerification:
        broken_seq, reason = self._break if self._break is not None else (None, None)
        return ChainVerification(
            chain_id=self.chain_id,
            entries_checked=self._count,
            last_seq=self._last_seq,
            last_hash=self._last_hash,
            broken_seq=broken_seq,
            reason=reason,
        )


def verify_chain(chain_id: str, entries: Iterable[StoredEntry]) -> ChainVerification:
    """Recompute a chain read in `seq` order (pure: no I/O).

    Detects a modified entry (its hash, or the next `prev_hash` if the hash was recomputed too),
    a removed or inserted entry (`seq` gap). Removing the last entries leaves a valid shorter
    chain: the daily anchoring of the last hash (phase 2, H-17) closes that gap.
    """
    verifier = ChainVerifier(chain_id)
    for entry in entries:
        if not verifier.feed(entry):
            break
    return verifier.result()


_READ_BATCH = text(
    "SELECT seq, occurred_at, organization_id, actor_id, actor_role, actor_system, operation,"
    " object_type, object_id, details, prev_hash, entry_hash FROM app.audit_log"
    " WHERE chain_id = :chain AND seq > :after ORDER BY seq LIMIT :limit"
)


def _details(value: object) -> dict[str, JsonValue]:
    loaded = json.loads(value) if isinstance(value, str) else value
    if not isinstance(loaded, dict):
        raise InvalidAuditEntryError("details are a JSON object")
    return loaded


def _record(row: Row[Any]) -> AuditRecord:
    return AuditRecord(
        seq=int(row.seq),
        occurred_at=row.occurred_at,
        organization_id=row.organization_id,
        actor_id=row.actor_id,
        actor_role=row.actor_role,
        actor_system=row.actor_system,
        operation=row.operation,
        object_type=row.object_type,
        object_id=row.object_id,
        details=_details(row.details),
    )


async def _stored_entries(session: AsyncSession, chain: str) -> AsyncIterator[StoredEntry]:
    after = 0
    while True:
        rows = (
            await session.execute(_READ_BATCH, {"chain": chain, "after": after, "limit": _BATCH})
        ).all()
        for row in rows:
            yield StoredEntry(
                record=_record(row),
                prev_hash=str(row.prev_hash),
                entry_hash=str(row.entry_hash),
            )
        if len(rows) < _BATCH:
            return
        after = int(rows[-1].seq)


class AuditChainVerifier:
    """Verifies a stored chain, then journals `AUDIT_CHAIN_VERIFIED` in it (valid or broken).

    The chain is read in its own scope (organisation, or platform for `platform`), never with
    BYPASSRLS (DATABASE_DESIGN.md §4.5). Reading holds no journal lock: entries appended
    meanwhile are verified next time. The result entry is appended in a second transaction, so
    it never takes the chain's lock during the read.
    """

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], audit: AuditLog | None = None
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()

    async def verify(self, organization_id: UUID | None) -> ChainVerification:
        """The chain of the organisation; `None`: the `platform` chain."""
        scope = verification_scope(organization_id)
        async with UnitOfWork(self._sessions, scope) as uow:
            result = await read_chain(uow, organization_id)
        async with UnitOfWork(self._sessions, scope) as uow:
            await journal_verification(uow, result, audit=self._audit)
        return result


async def read_chain(uow: UnitOfWork, organization_id: UUID | None) -> ChainVerification:
    """Recompute a stored chain in the transaction of `uow`, opened in the chain's scope."""
    chain = chain_id_for(organization_id)
    verifier = ChainVerifier(chain)
    async for entry in _stored_entries(uow.session, chain):
        if not verifier.feed(entry):
            break
    return verifier.result()


async def journal_verification(
    uow: UnitOfWork,
    result: ChainVerification,
    verification_id: UUID | None = None,
    *,
    audit: AuditLog | None = None,
) -> None:
    """Append `AUDIT_CHAIN_VERIFIED` to the verified chain, with the report's id if any."""
    details = result.details()
    if verification_id is not None:
        details["verification_id"] = str(verification_id)
    await (audit or AuditLog()).append(
        uow,
        AuditActor.system_actor(VERIFIER_ACTOR),
        AuditOperation.AUDIT_CHAIN_VERIFIED,
        "audit_log",
        None,
        details,
    )


def verification_scope(organization_id: UUID | None) -> DbScope:
    """Scope that reads and extends a chain: its organisation, or the platform (DB-04)."""
    if organization_id is None:
        return DbScope.for_platform()
    return DbScope.for_organization(organization_id)


# --- Reading the journal of an organisation (E13.1a) -----------------------------------------

_ENTRY = table(
    "audit_log",
    column("id", Uuid),
    column("chain_id", String),
    column("seq", BigInteger),
    column("occurred_at", DateTime(timezone=True)),
    column("organization_id", Uuid),
    column("actor_id", Uuid),
    column("actor_role", String),
    column("actor_system", String),
    column("operation", String),
    column("object_type", String),
    column("object_id", Uuid),
    column("details", JSONB),
    schema="app",
)


@dataclass(frozen=True, slots=True)
class AuditFilters:
    """Filters of the journal; `None`: no filter. The period is `[since, until)`."""

    object_type: str | None = None
    object_id: UUID | None = None
    operation: str | None = None
    actor_id: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True, slots=True)
class JournalEntry:
    id: UUID
    record: AuditRecord


# Any: a row of several columns; `AccessPolicy.filter_query` only adds a WHERE clause.
def entries_query(
    organization_id: UUID, filters: AuditFilters, *, before: int | None, limit: int
) -> Select[Any]:
    """Entries of the organisation's chain, by decreasing `seq` (`before`: keyset position)."""
    c = _ENTRY.c
    query = select(_ENTRY).where(c.chain_id == chain_id_for(organization_id))
    for matched, value in (
        (c.object_type, filters.object_type),
        (c.object_id, filters.object_id),
        (c.operation, filters.operation),
        (c.actor_id, filters.actor_id),
    ):
        if value is not None:
            query = query.where(matched == value)
    if filters.since is not None:
        query = query.where(c.occurred_at >= filters.since)
    if filters.until is not None:
        query = query.where(c.occurred_at < filters.until)
    if before is not None:
        query = query.where(c.seq < before)
    return query.order_by(c.seq.desc()).limit(limit)


async def read_entries(session: AsyncSession, query: Select[Any]) -> list[JournalEntry]:
    """Run an `entries_query` already restricted to the rights of the caller."""
    return [
        JournalEntry(id=row.id, record=_record(row)) for row in (await session.execute(query)).all()
    ]
