"""`kimoko bootstrap-canary`: the canary organisation and its private document (E11.8, SEC-19,
ROAD-05, ADR 0082). Idempotent: run again, it adds nothing that is already there.

The organisation publishes nothing and is never published: a canary string seen on the public
side (portal, public API, OAI-PMH, public database or bucket) is a leak. It holds one private
document (`internal_visibility = restricted`, H-21) of its author, with:

- one **archived** page, sealed by the real archiving (`PageArchiveService.archive_reviewed`:
  the same checks, PDF/A and seal as `preview` then `archive`), the content a faulty publication
  would leak first;
- one page **in construction**, the content the private search must never show to anybody else.

Every canary string is `kimokocanari <16 hex digits>`, drawn at each run: the first word is fixed
(`CANARY_WORD`), so the daily probe of E15.6 can look for that single word without storing the
strings. The strings never reach a technical log: identifiers only.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.pagination import CursorCodec
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.modules.archiving.api import PageArchiveService
from kimoko.modules.documents.api import DocumentService, NewBlock, PageService
from kimoko.modules.documents.api import register_policies as register_documents_policies
from kimoko.modules.identity.api import CanaryMemberService, member_policy

_log = structlog.get_logger("kimoko.admin.canary")

CANARY_WORD: Final = "kimokocanari"
DOCUMENT_SLUG: Final = "canari"
_LOCALE: Final = "fr"


def canary_string() -> str:
    """A fresh canary string: the fixed word, then 16 random hexadecimal digits."""
    return f"{CANARY_WORD} {secrets.token_hex(8)}"


def _rich(value: str) -> dict[str, object]:
    paragraph = {"type": "paragraph", "content": [{"type": "text", "text": value}]}
    return {"type": "doc", "content": [paragraph]}


class _NoFiles:
    """The canary pages hold text blocks only: no file is ever attachable."""

    async def uploaded_by(
        self, uow: UnitOfWork, organization_id: UUID, user_id: UUID, file_id: UUID, *, purpose: str
    ) -> bool:
        return False


@dataclass(frozen=True, slots=True)
class CanaryRequest:
    slug: str
    name: str


@dataclass(frozen=True, slots=True)
class CanaryResult:
    organization_id: UUID
    user_id: UUID
    document_id: UUID
    archived_page_id: UUID | None  # None: an archived page was already there
    draft_page_id: UUID | None  # None: a page in construction was already there
    organization_created: bool
    document_created: bool


class CanaryOrganizationService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], archive: PageArchiveService
    ) -> None:
        self._sessions = sessions
        self._archive = archive
        self._registry = PolicyRegistry()
        register_documents_policies(self._registry)
        # Only `list` reads a cursor, and none outlives this command: an ephemeral key.
        cursors = CursorCodec([secrets.token_bytes(32)])
        self._documents = DocumentService(sessions, cursors)
        self._pages = PageService(sessions, cursors, _NoFiles())

    async def run(self, request: CanaryRequest) -> CanaryResult:
        member = await CanaryMemberService(self._sessions).ensure(
            slug=request.slug, name=request.name
        )
        policy = await self._policy(member.organization_id, member.user_id)
        document_id, document_created = await self._document(policy)
        listed = await self._pages.list(policy, document_id, state=None, limit=100, cursor=None)
        states = {page.state for page in listed.items}
        archived_page_id = (
            None if "archived" in states else await self._archived_page(policy, document_id)
        )
        draft_page_id = None if "draft" in states else await self._draft_page(policy, document_id)
        result = CanaryResult(
            organization_id=member.organization_id,
            user_id=member.user_id,
            document_id=document_id,
            archived_page_id=archived_page_id,
            draft_page_id=draft_page_id,
            organization_created=member.organization_created,
            document_created=document_created,
        )
        _log.info(
            "canary_organization_ready",
            organization_id=str(result.organization_id),
            document_id=str(result.document_id),
            organization_created=result.organization_created,
            document_created=result.document_created,
            archived_page_added=archived_page_id is not None,
            draft_page_added=draft_page_id is not None,
        )
        return result

    async def _policy(self, organization_id: UUID, user_id: UUID) -> AccessPolicy:
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            policy = await member_policy(uow, organization_id, user_id, self._registry)
        if policy is None:  # pragma: no cover - the membership was just ensured
            raise RuntimeError("canary membership missing")
        return policy

    async def _document(self, policy: AccessPolicy) -> tuple[UUID, bool]:
        listed = await self._documents.list(
            policy, mine=True, state=None, q=None, sort="created", limit=100, cursor=None
        )
        for record in listed.items:
            if record.slug == DOCUMENT_SLUG:
                return record.id, False
        created = await self._documents.create(
            policy,
            title=f"Fonds privé {canary_string()}",
            slug=DOCUMENT_SLUG,
            description=f"Document canari, jamais publié. {canary_string()}",
            internal_visibility="restricted",  # H-21: not even the other authors read it
            language=_LOCALE,
        )
        return created.record.id, True

    async def _archived_page(self, policy: AccessPolicy, document_id: UUID) -> UUID:
        page = await self._pages.create(
            policy,
            document_id,
            title=f"Page archivée {canary_string()}",
            author_label=f"Auteur {canary_string()}",
            unsourced_accepted=True,
            blocks=[NewBlock(type="text", text_content=_rich(f"Mémoire {canary_string()}"))],
        )
        archived = await self._archive.archive_reviewed(policy, page.record.id, locale=_LOCALE)
        return archived.sealed.page_id

    async def _draft_page(self, policy: AccessPolicy, document_id: UUID) -> UUID:
        page = await self._pages.create(
            policy,
            document_id,
            title=f"Brouillon {canary_string()}",
            blocks=[NewBlock(type="text", text_content=_rich(f"Mémoire {canary_string()}"))],
        )
        return page.record.id
