"""Publication of a `ready` request (E11.3b3, ADR 0072): the handler of `PublicationReady`.

All in the handler's private transaction, the request locked (`FOR UPDATE`, decision 6):

1. The request must still be `ready` and the campaign of the event its latest, ready (INV-11);
   otherwise nothing happens (a replay, a cancelled request, a newer campaign).
2. The slug guard (decision 7): a publication of another request holding the slug of the
   document refuses before anything is written; so do `pub` ids owned by another request.
3. The scope is resolved again (INV-3), less the pages archived after the start of the campaign
   (INV-11: not checked by it; they follow the future pages, E11.7a, ADR 0078), and the archived
   files read through the seal verification: a seal or a file not intact refuses. The copy
   domain chooses the blocks (INV-8, INV-12) and the copy maker makes and checks the files
   (ADR 0069, 0070).
4. Writes in the order of ARCHITECTURE.md §12.6: the bucket `public`, then `pub` (one public
   transaction), then the private rows, the journal, the outbox and `ready → published`; then the
   cache purge. A replay takes the same ids (decision 1) and writes the same keys.

Any refusal raises `PublishError` (or the error of the copy): the job fails and stays visible.
The organisation's publisher lock is taken shared first: `publisher rebuild` (E11.3c, ADR 0073)
holds it exclusively, so no publication runs while the public zone is rebuilt.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Protocol
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.modules.archiving.api import (
    ExaminedPage,
    PageLabels,
    RenditionBlock,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.documents.api import (
    PublicationSource,
    SourcePageWithBlocks,
    read_publication_source,
    read_scope_catalog,
)
from kimoko.modules.identity.api import display_names, organization_brief
from kimoko.modules.ingestion.api import read_recognized_texts
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.copy_files import PublicFile
from kimoko.modules.publication.domain.public_copy import (
    CopyBlock,
    CopyPage,
    PageCopy,
    select_publication_copies,
)
from kimoko.modules.publication.domain.request_state import RequestState, require_transition
from kimoko.modules.publication.events import PublicationPublished
from kimoko.modules.publication.publisher.assembly import (
    AssembledPublication,
    PageInput,
    PrivateIds,
    PublicIds,
    assemble,
    resolve_ids,
)
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import checks, requests
from kimoko.modules.publication.repositories.policies import read_active_policies
from kimoko.modules.publication.services.copy_labels import public_copy_labels
from kimoko.modules.publication.services.requests import resolve_items

__all__ = [
    "ArchivedPageReader",
    "CopyMaker",
    "PublishError",
    "PublishOutcome",
    "PublishTools",
    "WordPositionsReader",
    "build_page_inputs",
    "checked_pages",
    "publish_ready_request",
    "write_public",
]

PUBLISHER_ACTOR: Final = AuditActor.system_actor("system:publisher")
_OK: Final = "ok"
_IMAGE: Final = "image"
_PDF: Final = "pdf"
_TEXT: Final = "text"

type WordPositionsReader = Callable[
    [UnitOfWork, UUID, Sequence[UUID]], Awaitable[Mapping[UUID, Mapping[str, object]]]
]


class PublishError(Exception):
    """The request is not published: `slug_taken`, `checks_not_ready`, `source_missing`,
    `organization_missing`, `nothing_to_publish`, `archived_files_not_intact`,
    `block_type_not_publishable`. The code
    only, never a value of the content (DB-17)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ArchivedPageReader(Protocol):
    """`archiving.api.SealVerification`: the files of an archived page hashed again, in clear."""

    async def examine(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        inspect: Callable[[bytes], bytes],
    ) -> ExaminedPage[bytes] | None: ...


class CopyMaker(Protocol):
    """`providers.public_copy_maker.PublicCopyMaker` (ADR 0069, 0070)."""

    async def whole_page(
        self, page_id: UUID, archived_pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]: ...

    async def partial_page(
        self, page_id: UUID, page: RenditionPage, labels: PageLabels, *, today: date
    ) -> tuple[PublicFile, ...]: ...

    async def image_block(
        self, page_id: UUID, block_id: UUID, image: bytes, *, today: date
    ) -> tuple[PublicFile, ...]: ...

    async def pdf_block(
        self, page_id: UUID, block_id: UUID, pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]: ...

    def text_files(
        self, page_id: UUID, copy: PageCopy, *, today: date
    ) -> tuple[PublicFile, ...]: ...


@dataclass(frozen=True, slots=True)
class PublishTools:
    maker: CopyMaker
    archived: ArchivedPageReader
    word_positions: WordPositionsReader  # `ingestion.api.read_word_positions`, store and keys bound
    oai_domain: str  # the host of the portal (`KIMOKO_PUBLIC_URL`)
    portal_url: str  # `KIMOKO_PUBLIC_URL`, for the portal identifier in Dublin Core
    locale: str = "fr"  # the labels of a partial copy (H-16)


@dataclass(frozen=True, slots=True)
class PublishOutcome:
    publication_id: UUID
    page_count: int
    file_count: int


def _clear(content: bytes) -> bytes:
    return content


async def publish_ready_request(
    uow: UnitOfWork,
    zone: PublicZone,
    tools: PublishTools,
    *,
    organization_id: UUID,
    request_id: UUID,
    run_id: UUID,
) -> PublishOutcome | None:
    """None when there is nothing to publish (no longer `ready`, or a newer campaign)."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    request = await requests.read(uow.session, org, request_id, lock=True)
    if request is None or request.state is not RequestState.READY:
        return None
    last = await checks.read_last_run(uow.session, org, request_id)
    if last is None or last.id != run_id:
        return None  # the event of an older campaign: the latest one sends its own
    active = await read_active_policies(uow.session, org)
    if not last.ready({p.code for p in active if p.severity is Severity.BLOCKING}):
        raise PublishError("checks_not_ready")  # INV-11, checked again

    items = await requests.list_scope(uow.session, org, request_id)
    catalog = await read_scope_catalog(uow, org, request.document_id)
    resolution = resolve_items(items, catalog)  # INV-3, INV-12: refuses a draft or a sacred block
    source = await read_publication_source(uow, org, request.document_id, resolution.page_ids)
    if source is None or len(source.pages) != len(resolution.page_ids):
        raise PublishError("source_missing")
    organization = await organization_brief(uow, org)
    if organization is None:
        raise PublishError("organization_missing")

    private, public = await _existing_ids(uow, zone, org, request_id, source.document.slug)

    now = clock.now()
    checked = checked_pages(source, resolution.page_ids, last.started_at)
    inputs = await build_page_inputs(
        uow, tools, org, source, checked, resolution.block_ids, today=now.date()
    )
    if not inputs:
        raise PublishError("nothing_to_publish")  # no page keeps a block: nothing to show
    publication_ids = resolve_ids(
        [(page.source.page.id, page.copy.number) for page in inputs],
        private=private,
        public=public,
    )
    validators = {
        block.validated_by
        for page in inputs
        for block in page.source.blocks
        if block.validated_by is not None
    }
    names = await display_names(uow, org, sorted(validators)) if validators else {}
    assembled = assemble(
        publication_ids=publication_ids,
        organization=organization,
        document=source.document,
        options=request.options,
        pages=inputs,
        validator_names=names,
        published_at=now,
        oai_domain=tools.oai_domain,
        portal_url=tools.portal_url,
    )

    await write_public(zone, assembled)
    await private_writes.insert_publication(
        uow.session,
        organization_id=org,
        request_id=request_id,
        document_id=request.document_id,
        assembled=assembled,
        at=now,
    )
    file_count = sum(len(page.representations) for page in assembled.pages)
    await AuditLog().append(
        uow,
        PUBLISHER_ACTOR,
        AuditOperation.PUBLICATION_PUBLISHED,
        "publication",
        assembled.publication_id,
        {
            "request_id": str(request_id),
            "run_id": str(run_id),
            "pages": len(assembled.pages),
            "partial_pages": sum(not page.is_full_page for page in assembled.pages),
            "files": file_count,
        },
    )
    await Outbox().add(
        uow,
        PUBLISHER_ACTOR,
        PublicationPublished(
            publication_id=assembled.publication_id,
            request_id=request_id,
            document_id=request.document_id,
        ),
    )
    require_transition(request.state, RequestState.PUBLISHED)
    await requests.set_state(uow.session, org, request_id, RequestState.PUBLISHED, at=now)
    await zone.purger.purge(assembled.publication_id)  # never fails the publication (ADR 0071)
    return PublishOutcome(assembled.publication_id, len(assembled.pages), file_count)


def checked_pages(
    source: PublicationSource, page_ids: Sequence[UUID], campaign_started_at: datetime
) -> tuple[UUID, ...]:
    """The covered pages the campaign checked (INV-11): a page archived after the campaign
    started was not in it. It is left out here and follows the future pages (R15, H-03;
    E11.7a, ADR 0078) once the request is published. Equal times count as checked: the campaign
    reads the document after its start."""
    archived_at = {page.page.id: page.page.archived_at for page in source.pages}
    return tuple(
        page_id
        for page_id in page_ids
        if (at := archived_at.get(page_id)) is not None and at <= campaign_started_at
    )


async def _existing_ids(
    uow: UnitOfWork, zone: PublicZone, org: UUID, request_id: UUID, slug: str
) -> tuple[PrivateIds | None, PublicIds | None]:
    """Decisions 1 and 7: the ids to take again, after the slug guard."""
    holder = await private_writes.active_slug_holder(uow.session, org, slug)
    if holder is not None and holder != request_id:
        raise PublishError("slug_taken")
    private = await private_writes.existing_publication(uow.session, org, request_id)
    async with zone.transaction() as session:
        public = await public_zone.active_publication_by_slug(session, org, slug)
    if public is not None and private is None:
        owner = await private_writes.request_of_publication(uow.session, org, public.publication_id)
        if owner is not None and owner != request_id:
            raise PublishError("slug_taken")
    return private, public


async def build_page_inputs(
    uow: UnitOfWork,
    tools: PublishTools,
    org: UUID,
    source: PublicationSource,
    page_ids: Sequence[UUID],
    block_ids: Sequence[UUID],
    *,
    today: date,
) -> list[PageInput]:
    """The copy of each covered page that keeps a block, with its public files made from the
    intact archived files. Shared by the publication and `publisher rebuild` (E11.3c)."""
    copies = await _copies(uow, tools, org, source, page_ids, block_ids)
    return [
        PageInput(page, copy, await _files(uow, tools, org, page, copy, source, today))
        for page, copy in _paired(source, copies)
    ]


async def _copies(
    uow: UnitOfWork,
    tools: PublishTools,
    org: UUID,
    source: PublicationSource,
    page_ids: Sequence[UUID],
    block_ids: Sequence[UUID],
) -> tuple[PageCopy, ...]:
    texts = {
        text.block_id: text.plain_text for text in await read_recognized_texts(uow, org, page_ids)
    }
    positions = await tools.word_positions(uow, org, page_ids)
    pages = [
        CopyPage(
            id=page.page.id,
            number=page.page.number if page.page.number is not None else 0,
            state=page.page.state,
            blocks=tuple(
                CopyBlock(
                    id=block.id,
                    position=block.position,
                    block_type=block.type,
                    sensitivity=block.sensitivity,
                    source_count=block.source_count,
                    text=texts.get(block.id),
                    positions=positions.get(block.id),
                )
                for block in page.blocks
            ),
        )
        for page in source.pages
    ]
    return select_publication_copies(pages, page_ids, block_ids)


def _paired(
    source: PublicationSource, copies: Sequence[PageCopy]
) -> list[tuple[SourcePageWithBlocks, PageCopy]]:
    by_id = {page.page.id: page for page in source.pages}
    return [(by_id[copy.page_id], copy) for copy in copies]


async def _files(
    uow: UnitOfWork,
    tools: PublishTools,
    org: UUID,
    page: SourcePageWithBlocks,
    copy: PageCopy,
    source: PublicationSource,
    today: date,
) -> tuple[PublicFile, ...]:
    """The public files of one page, from the clear bytes of its intact archived files."""
    page_id = page.page.id
    examined = await tools.archived.examine(uow, org, page_id, _clear)
    if examined is None or not examined.sealed:
        raise PublishError("archived_files_not_intact")
    if any(f.outcome != _OK or f.inspection is None for f in examined.files):
        raise PublishError("archived_files_not_intact")
    clear = {f.file_id: f for f in examined.files}
    blocks = {block.id: block for block in page.blocks}
    kept = [blocks[public.id] for public in copy.blocks]
    if any(block.type not in (_TEXT, _IMAGE, _PDF) for block in kept):
        raise PublishError("block_type_not_publishable")  # audio (ADR 0067)

    def content(file_id: UUID | None) -> bytes:
        found = clear.get(file_id) if file_id is not None else None
        if found is None or found.inspection is None:
            raise PublishError("archived_files_not_intact")
        return found.inspection

    files: list[PublicFile] = []
    if copy.is_partial:
        labels, excerpt = public_copy_labels(tools.locale)
        rendition = RenditionPage(
            title=page.page.title,
            language=source.document.language,
            date_start=page.page.page_date_start,
            date_end=page.page.page_date_end,
            date_precision=page.page.date_precision,
            author_label=page.page.author_label,
            section_label=page.page.section_label,
            blocks=tuple(
                RenditionBlock(
                    position=block.position,
                    type=block.type,
                    language=block.language,
                    caption=block.caption,
                    text_content=block.text_content,
                    file=None
                    if block.file_id is None
                    else _rendition_file(clear[block.file_id].media_type, content(block.file_id)),
                )
                for block in kept
            ),
            excerpt=excerpt,
        )
        files += await tools.maker.partial_page(page_id, rendition, labels, today=today)
    else:  # R16: the archived PDF/A, cleaned
        files += await tools.maker.whole_page(
            page_id, content(page.page.archival_file_id), today=today
        )
    for block in kept:
        if block.type == _IMAGE:
            files += await tools.maker.image_block(
                page_id, block.id, content(block.file_id), today=today
            )
        elif block.type == _PDF:
            files += await tools.maker.pdf_block(
                page_id, block.id, content(block.file_id), today=today
            )
    files += tools.maker.text_files(page_id, copy, today=today)
    return tuple(files)


def _rendition_file(media_type: str, data: bytes) -> RenditionFile:
    return RenditionFile(media_type, hashlib.sha256(data).hexdigest(), len(data), data)


async def write_public(zone: PublicZone, assembled: AssembledPublication) -> None:
    """The bucket first (content addressed: a replay rewrites nothing), then `pub`."""
    for page in assembled.pages:
        for key, file in page.uploads:
            await zone.bucket.put(key, file.data, content_type=file.media_type)
    async with zone.transaction() as session:
        await public_zone.write_publication(session, assembled.content, at=assembled.published_at)
