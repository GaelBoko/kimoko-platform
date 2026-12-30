"""`kimoko publisher rebuild --org <slug>` (E11.3c, ADR 0003, ADR 0073): the public zone of one
organisation made again from the private zone alone.

Under the organisation's publisher lock, held exclusively for the whole run (no publication runs
meanwhile, ADR 0073):

1. Each `published` publication is rebuilt in its own private transaction, the publication locked
   (`FOR UPDATE`). Its recorded pages, blocks and dates are taken as they are (the scope of the
   request is not resolved again); the files are made again from the intact archived files with
   the bricks of the publication (E11.3b3). The rendering is deterministic: every file made again
   must carry the key and the hash recorded in `public_representation`, and every page its
   `public_sha256`. Otherwise (decision 1) nothing is written for that publication, its public
   state stays as it is and the run reports it (`mismatch`).
2. Any active `pub` publication that is not `published` in the private zone is withdrawn (H-23):
   a `suspended` one is absent from the public zone (decision 2).
3. Any object of the organisation's prefix in the bucket `public` that no recorded file of a
   `published` publication names is deleted.
4. `PUBLIC_ZONE_REBUILT` is journalled with counts only (decision 3, DB-17).

Other organisations are never read nor touched.

`republish_publication` (E12.1b, ADR 0084) makes the recorded copy of one publication again, the
same way, when it is resumed after a suspension: under the publisher lock taken shared, like the
other handlers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import KimokoError
from kimoko.modules.archiving.api import read_withdrawal_notices
from kimoko.modules.documents.api import read_publication_source
from kimoko.modules.identity.api import OrganizationBrief, display_names, organization_brief
from kimoko.modules.publication.domain.copy_files import PublicCopyError
from kimoko.modules.publication.domain.options import RequestOptions
from kimoko.modules.publication.publisher.assembly import (
    AssembledPublication,
    PublicationIds,
    assemble,
    assemble_notice,
)
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone, recorded
from kimoko.modules.publication.publisher.repositories.recorded import (
    RecordedFile,
    RecordedPage,
    RecordedPublication,
)
from kimoko.modules.publication.publisher.rows import PubNotice
from kimoko.modules.publication.publisher.service import (
    PUBLISHER_ACTOR,
    PublishError,
    PublishTools,
    build_page_inputs,
    write_public,
)
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import requests

__all__ = ["RebuildReport", "rebuild_organization", "republish_publication"]

_log = structlog.get_logger(__name__)
_MISMATCH = "mismatch"


@dataclass
class RebuildReport:
    rebuilt: list[UUID] = field(default_factory=list)
    withdrawn: list[UUID] = field(default_factory=list)  # `pub` publications no longer published
    refused: dict[UUID, str] = field(default_factory=dict)  # publication -> code, nothing written
    deleted_objects: int = 0

    @property
    def complete(self) -> bool:
        return not self.refused


class _Refused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def rebuild_organization(
    sessions: async_sessionmaker[AsyncSession],
    zone: PublicZone,
    tools: PublishTools,
    organization_id: UUID,
) -> RebuildReport:
    org = organization_id
    scope = DbScope.for_organization(org)
    report = RebuildReport()
    async with UnitOfWork(sessions, scope) as lock:
        await private_writes.lock_publisher(lock.session, org, exclusive=True)
        published = await recorded.published_ids(lock.session, org)
        for publication_id in published:
            try:
                async with UnitOfWork(sessions, scope) as uow:
                    if await _rebuild_one(uow, zone, tools, org, publication_id):
                        report.rebuilt.append(publication_id)
            except _Refused as refused:
                report.refused[publication_id] = refused.code
            except (PublishError, PublicCopyError) as error:
                report.refused[publication_id] = error.code
            except KimokoError as error:
                report.refused[publication_id] = str(error.code)
        for publication_id in report.rebuilt:
            await zone.purger.purge(publication_id)

        keep = set(published)
        now = clock.now()
        async with zone.transaction() as session:
            stale = [
                p for p in await public_zone.active_publication_ids(session, org) if p not in keep
            ]
            for publication_id in stale:
                await public_zone.withdraw_publication(session, publication_id, at=now)
        report.withdrawn = stale
        for publication_id in stale:
            await zone.purger.purge(publication_id)

        kept_keys = await recorded.recorded_object_keys(lock.session, org)
        for key in await zone.bucket.list_keys(f"{org}/"):
            if key not in kept_keys:
                await zone.bucket.delete(key)
                report.deleted_objects += 1

        await AuditLog().append(
            lock,
            PUBLISHER_ACTOR,
            AuditOperation.PUBLIC_ZONE_REBUILT,
            "organization",
            org,
            {
                "rebuilt": len(report.rebuilt),
                "withdrawn": len(report.withdrawn),
                "refused": len(report.refused),
                "deleted_objects": report.deleted_objects,
            },
        )
    _log.info(
        "public_zone_rebuilt",
        organization_id=str(org),
        rebuilt=len(report.rebuilt),
        withdrawn=len(report.withdrawn),
        refused={str(k): v for k, v in report.refused.items()},
        deleted_objects=report.deleted_objects,
    )
    return report


async def republish_publication(
    uow: UnitOfWork,
    zone: PublicZone,
    tools: PublishTools,
    organization_id: UUID,
    publication_id: UUID,
) -> bool:
    """False when the publication is not `published` (suspended again, withdrawn meanwhile): its
    copy stays absent. A copy that can no longer be made as recorded raises `PublishError` and
    writes nothing (decision 1): the job fails and stays visible, `publisher rebuild` reports it."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    try:
        if not await _rebuild_one(uow, zone, tools, org, publication_id):
            return False
    except _Refused as refused:
        raise PublishError(refused.code) from None
    async with zone.transaction() as session:
        await public_zone.mark_republished(session, publication_id, at=clock.now())
    await zone.purger.purge(publication_id)
    return True


async def _rebuild_one(
    uow: UnitOfWork, zone: PublicZone, tools: PublishTools, org: UUID, publication_id: UUID
) -> bool:
    """False when the publication is no longer `published` (ended meanwhile)."""
    publication = await recorded.lock_published(uow.session, org, publication_id)
    if publication is None:
        return False
    pages = await recorded.recorded_pages(uow.session, org, publication_id)
    files = await recorded.recorded_files(uow.session, org, publication_id)
    request = await requests.read(uow.session, org, publication.request_id)
    if request is None:
        raise _Refused("source_missing")
    page_ids = [page.source_page_id for page in pages]
    source = await read_publication_source(uow, org, publication.document_id, page_ids)
    if source is None or len(source.pages) != len(pages):
        raise _Refused("source_missing")
    organization = await organization_brief(uow, org)
    if organization is None:
        raise _Refused("organization_missing")

    by_source = {page.page.id: page for page in source.pages}
    block_ids = [
        block
        for page in pages
        for block in (
            page.included_block_ids or tuple(b.id for b in by_source[page.source_page_id].blocks)
        )
    ]
    inputs = await build_page_inputs(
        uow, tools, org, source, page_ids, block_ids, today=clock.now().date()
    )
    validators = {
        block.validated_by
        for page in inputs
        for block in page.source.blocks
        if block.validated_by is not None
    }
    names = await display_names(uow, org, sorted(validators)) if validators else {}
    assembled = assemble(
        publication_ids=PublicationIds(
            publication.id, {page.source_page_id: page.id for page in pages}
        ),
        organization=organization,
        document=source.document,
        options=request.options,
        pages=inputs,
        validator_names=names,
        published_at=publication.published_at,
        oai_domain=tools.oai_domain,
        portal_url=tools.portal_url,
    )
    if not _same(assembled, publication, pages, files):
        raise _Refused(_MISMATCH)  # decision 1: the recorded copy can no longer be made again
    notices = await _notices(uow, org, publication, request.options, organization)
    await write_public(zone, assembled)
    if notices:
        async with zone.transaction() as session:
            for notice, at in notices:
                await public_zone.write_notice(session, publication.id, notice, at=at)
    return True


async def _notices(
    uow: UnitOfWork,
    org: UUID,
    publication: recorded.RecordedPublication,
    options: RequestOptions,
    organization: OrganizationBrief,
) -> list[tuple[PubNotice, datetime]]:
    """The notices of the pages withdrawn from the publication (H-02, E12.4b2), dated when they
    were removed: the same rows as `publication.on_page_withdrawn` wrote."""
    removed = await recorded.recorded_notices(uow.session, org, publication.id)
    if not removed:
        return []
    source_ids = [notice.source_page_id for notice in removed]
    texts = await read_withdrawal_notices(uow, org, source_ids)
    source = await read_publication_source(uow, org, publication.document_id, source_ids)
    if source is None or len(source.pages) != len(removed) or set(texts) != set(source_ids):
        raise _Refused("source_missing")
    by_source = {page.page.id: page.page for page in source.pages}
    return [
        (
            assemble_notice(
                by_source[notice.source_page_id],
                notice.id,
                organization,
                source.document,
                options,
                texts[notice.source_page_id],
            ),
            notice.removed_at,
        )
        for notice in removed
    ]


def _same(
    assembled: AssembledPublication,
    publication: RecordedPublication,
    pages: list[RecordedPage],
    files: list[RecordedFile],
) -> bool:
    """The copy made again is the recorded one: dates, slug, pages, hashes and keys."""
    if (assembled.public_slug, assembled.expires_at, assembled.download_terms) != (
        publication.public_slug,
        publication.expires_at,
        publication.download_terms,
    ):
        return False
    made_pages = {
        (
            p.publication_page_id,
            p.source_page_id,
            p.number,
            frozenset(p.included_block_ids),
            p.public_sha256,
        )
        for p in assembled.pages
    }
    recorded_pages = {
        (p.id, p.source_page_id, p.number, frozenset(p.included_block_ids), p.public_sha256)
        for p in pages
    }
    made_files = {
        (r.publication_page_id, r.kind.value, r.block_id, r.public_object_key, r.sha256)
        for p in assembled.pages
        for r in p.representations
    }
    recorded_files = {
        (f.publication_page_id, f.kind, f.block_id, f.public_object_key, f.sha256) for f in files
    }
    return made_pages == recorded_pages and made_files == recorded_files
