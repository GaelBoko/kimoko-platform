"""A future page added to its publication online (R15, H-03; E11.7b, ADR 0080): the handler of
`PublicationPageReady` (E11.7a, ADR 0079).

All in the handler's private transaction, under the organisation's publisher lock taken shared
(ADR 0073), the request then the publication locked (`FOR UPDATE`):

1. Nothing happens (a replay, an ended publication, a newer campaign, a choice changed) unless:
   the request and the publication are `published`; the request still follows the whole document,
   `include_future_pages` and `publication.auto_publish_future_pages` still on (H-03); the
   campaign of the event is the latest of the page; the page is not in the publication yet.
2. Every active blocking rule of that campaign is `passed` (INV-11), checked again.
3. The scope of the request is resolved again (INV-3: excluded blocks and pages stay out; INV-12:
   a sacred block is left out) and only this page is kept; its files are made from the intact
   archived files, like a publication (`build_page_inputs`).
4. Errata (ADR 0072, decision 8): the numbers of the other page only when it is published in the
   same publication, both ways.
5. Writes in the order of ARCHITECTURE.md §12.6: the bucket `public`, `pub` (`add_page`, one
   public transaction), then the private rows, `PAGE_ADDED`, `PUBLICATION_PAGE_ADDED`; then the
   cache purge. A replay takes the `pub` page id of the same number: same keys, no double.

Any refusal raises `PublishError` (or the error of the copy): the job fails and stays visible.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from kimoko.core import clock, ids
from kimoko.core.audit import AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.modules.documents.api import read_publication_source, read_scope_catalog
from kimoko.modules.identity.api import display_names, organization_brief, organization_settings
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.future_pages import (
    auto_publish_enabled,
    follows_whole_document,
)
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.publisher.assembly import assemble_page, public_publication
from kimoko.modules.publication.publisher.repositories import (
    private_writes,
    public_zone,
    recorded,
)
from kimoko.modules.publication.publisher.service import (
    PUBLISHER_ACTOR,
    PublishError,
    PublishTools,
    build_page_inputs,
)
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import checks, publications, requests
from kimoko.modules.publication.repositories.policies import read_active_policies
from kimoko.modules.publication.services.requests import resolve_items

__all__ = ["PageAdded", "add_future_page"]


@dataclass(frozen=True, slots=True)
class PageAdded:
    publication_id: UUID
    page_id: UUID
    number: int
    file_count: int


async def add_future_page(
    uow: UnitOfWork,
    zone: PublicZone,
    tools: PublishTools,
    *,
    organization_id: UUID,
    request_id: UUID,
    publication_id: UUID,
    page_id: UUID,
    run_id: UUID,
) -> PageAdded | None:
    """None when there is nothing to add (see 1. above)."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    request = await requests.read(uow.session, org, request_id, lock=True)
    if request is None or request.state is not RequestState.PUBLISHED:
        return None
    publication = await recorded.lock_published(uow.session, org, publication_id)
    if publication is None or publication.request_id != request_id:
        return None  # suspended, withdrawn or expired meanwhile (E12.1)
    items = await requests.list_scope(uow.session, org, request_id)
    if not follows_whole_document(items, include_future_pages=request.options.include_future_pages):
        return None  # H-03: the author turned the future pages off
    if not auto_publish_enabled(await organization_settings(uow, org)):
        return None  # H-03: the organisation turned the automatic publication off
    last = await checks.read_last_page_run(uow.session, org, request_id, page_id)
    if last is None or last.id != run_id:
        return None  # the event of an older campaign of the page
    pages = await recorded.recorded_pages(uow.session, org, publication_id)
    published = {page.source_page_id: page for page in pages}
    if page_id in await publications.published_pages(uow.session, org, publication_id):
        return None  # a replay; a withdrawn page is never added again
    active = await read_active_policies(uow.session, org)
    if not last.ready({p.code for p in active if p.severity is Severity.BLOCKING}):
        raise PublishError("checks_not_ready")  # INV-11, checked again

    catalog = await read_scope_catalog(uow, org, request.document_id)
    resolution = resolve_items(items, catalog)  # INV-3, INV-12
    if page_id not in resolution.page_ids:
        return None  # excluded, or no longer archived (withdrawn, H-02)
    on_page = {block.id for block in catalog.blocks if block.page_id == page_id}
    block_ids = [block for block in resolution.block_ids if block in on_page]
    source = await read_publication_source(uow, org, request.document_id, [page_id])
    if source is None or len(source.pages) != 1:
        raise PublishError("source_missing")
    organization = await organization_brief(uow, org)
    if organization is None:
        raise PublishError("organization_missing")

    now = clock.now()
    inputs = await build_page_inputs(
        uow, tools, org, source, [page_id], block_ids, today=now.date()
    )
    if not inputs:
        return None  # no block kept: the page has no public copy (ADR 0068)
    page_input = inputs[0]
    number = page_input.copy.number

    async with zone.transaction() as session:
        if not await public_zone.publication_is_active(session, publication_id):
            raise PublishError("public_publication_missing")  # `publisher rebuild` repairs it
        public_page_id = await public_zone.page_id_by_number(session, publication_id, number)
    publication_page_id = public_page_id or ids.new_id()

    numbers = {source_id: page.number for source_id, page in published.items()}
    corrects_of = {p.id: p.corrects_page_id for p in catalog.pages}
    corrects, erratum, linked = _links(page_id, number, numbers, corrects_of)
    validators = {b.validated_by for b in page_input.source.blocks if b.validated_by is not None}
    names = await display_names(uow, org, sorted(validators)) if validators else {}
    assembled, pub_page = assemble_page(
        page_input,
        publication_page_id,
        organization,
        source.document,
        request.options,
        publication_id,
        names,
        corrects=corrects,
        erratum=erratum,
    )
    links = [
        public_zone.PageLinks(published[source_id].id, erratum=e, corrects=c)
        for source_id, (e, c) in linked.items()
    ]

    for key, file in assembled.uploads:  # content addressed: a replay rewrites nothing
        await zone.bucket.put(key, file.data, content_type=file.media_type)
    pub_publication = public_publication(
        publication_id,
        organization,
        source.document,
        request.options,
        published_at=publication.published_at,
        page_count=len(pages) + 1,  # not written: `add_page` recounts the pages in `pub`
    )
    async with zone.transaction() as session:
        await public_zone.add_page(session, pub_publication, pub_page, links=links, at=now)
    file_count = await private_writes.insert_page(
        uow.session,
        organization_id=org,
        request_id=request_id,
        publication_id=publication_id,
        page=assembled,
        run_id=run_id,
        at=now,
    )
    await AuditLog().append(
        uow,
        PUBLISHER_ACTOR,
        AuditOperation.PUBLICATION_PAGE_ADDED,
        "publication",
        publication_id,
        {
            "request_id": str(request_id),
            "run_id": str(run_id),
            "page_id": str(page_id),
            "number": number,
            "partial": not assembled.is_full_page,
            "files": file_count,
        },
    )
    await zone.purger.purge(publication_id)  # never fails the addition (ADR 0071)
    return PageAdded(publication_id, page_id, number, file_count)


def _links(
    page_id: UUID,
    number: int,
    published: Mapping[UUID, int],
    corrects_of: Mapping[UUID, UUID | None],
) -> tuple[int | None, int | None, dict[UUID, tuple[int | None, int | None]]]:
    """The erratum links of the new page (ADR 0072, decision 8), with the same rule as
    `assembly._errata` over the whole publication, so `publisher rebuild` writes the same rows
    (ADR 0073). Returns the number of the page it corrects and of its latest erratum, both when
    published, and the published pages to change: source page -> (new latest erratum, number of
    the page it corrects now published)."""
    numbers = {**published, page_id: number}
    errata: dict[UUID, int] = {}
    for source_id, page_number in numbers.items():
        corrected = corrects_of.get(source_id)
        if corrected is not None and corrected in numbers:
            errata[corrected] = max(errata.get(corrected, 0), page_number)
    corrected = corrects_of.get(page_id)
    corrects = numbers.get(corrected) if corrected is not None else None
    linked: dict[UUID, tuple[int | None, int | None]] = {}
    if corrected is not None and corrected in published and errata.get(corrected) == number:
        linked[corrected] = (number, None)  # the new page is the latest erratum of a published page
    for source_id in published:
        if corrects_of.get(source_id) == page_id:
            linked[source_id] = (None, number)  # a published erratum of the new page
    return corrects, errata.get(page_id), linked
