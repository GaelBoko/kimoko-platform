"""The campaign of a future page (R15, H-03; DOMAIN_MODEL.md §9.14; E11.7a, ADR 0078).

The place of H-03 that the pack names `publication.workflows.future_pages`. Called by the
handlers of `PageArchived` and `PublicationPublished`, in their transaction: for each publication
of the document that follows it whole (`domain/future_pages.py`), the request locked
(`FOR UPDATE`, so two jobs on the same document run one after the other), each page archived
after the request's campaign and not handled yet gets a campaign of its own, limited to that page
(`publication_check_run.page_id`).

- Every blocking rule `passed` (INV-11): `PublicationPageReady` goes to the outbox; the publisher
  adds the page without a new human validation (E11.7b).
- Otherwise the page is not published. The request stays `published` and the pages online are
  untouched; the page alone « needs correction »: its campaign, a `CHECK_FAILED` entry of the
  history and a notification to the author who asked for the publication (R14).

The rules that read the files need the `examiner`; without one they are `skipped`, never passed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.core.notifications import Notifier, notification_kind
from kimoko.modules.documents.api import read_scope_catalog
from kimoko.modules.identity.api import organization_settings
from kimoko.modules.publication.domain.future_pages import (
    FuturePage,
    auto_publish_enabled,
    follows_whole_document,
    future_pages,
)
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType
from kimoko.modules.publication.events import PublicationPageReady
from kimoko.modules.publication.repositories import checks, publications, requests
from kimoko.modules.publication.services.campaigns import PageExaminer, run_campaign

__all__ = [
    "FUTURE_PAGES_ACTOR",
    "NEEDS_CORRECTION",
    "FuturePageOutcome",
    "check_future_pages",
]

FUTURE_PAGES_ACTOR: Final = AuditActor.system_actor("system:future-pages")
# The author is told a future page was not published (H-03); in the application only by default,
# an organisation may turn the e-mail copy on (H-31).
NEEDS_CORRECTION: Final = notification_kind("publication_needs_correction")


@dataclass(frozen=True, slots=True)
class FuturePageOutcome:
    request_id: UUID
    page_id: UUID
    run_id: UUID
    ready: bool


async def check_future_pages(
    uow: UnitOfWork,
    organization_id: UUID,
    document_id: UUID,
    *,
    examiner: PageExaminer | None,
) -> list[FuturePageOutcome]:
    """The campaigns run for the future pages of the document, in page order (none when the
    organisation turned the automatic publication off)."""
    org = organization_id
    if not auto_publish_enabled(await organization_settings(uow, org)):
        return []
    outcomes: list[FuturePageOutcome] = []
    for following in await publications.following_publications(uow.session, org, document_id):
        outcomes += await _check_request(uow, org, following, examiner)
    return outcomes


async def _check_request(
    uow: UnitOfWork,
    org: UUID,
    following: publications.FollowingPublication,
    examiner: PageExaminer | None,
) -> list[FuturePageOutcome]:
    request = await requests.read(uow.session, org, following.request_id, lock=True)
    if request is None or request.state is not RequestState.PUBLISHED:
        return []  # ended meanwhile
    items = await requests.list_scope(uow.session, org, request.id)
    if not follows_whole_document(items, include_future_pages=request.options.include_future_pages):
        return []
    last = await checks.read_last_run(uow.session, org, request.id)
    if last is None:
        return []  # a published request always has its campaign
    catalog = await read_scope_catalog(uow, org, request.document_id)
    pending = future_pages(
        (FuturePage(p.id, p.state, p.archived_at) for p in catalog.pages),
        campaign_started_at=last.started_at,
        excluded=_excluded_pages(items),
        published=await publications.published_pages(uow.session, org, following.publication_id),
        checked=await checks.checked_future_pages(uow.session, org, request.id),
    )
    numbers = {page.id: page.number for page in catalog.pages}
    outcomes: list[FuturePageOutcome] = []
    for page_id in pending:
        campaign = await run_campaign(
            uow,
            FUTURE_PAGES_ACTOR,
            request,
            [ScopeItem(ScopeItemType.PAGE, page_id=page_id)],
            page_id=page_id,
            examiner=examiner,
        )
        ready = campaign.next_state is RequestState.READY
        if ready:
            await Outbox().add(
                uow,
                FUTURE_PAGES_ACTOR,
                PublicationPageReady(
                    request_id=request.id,
                    publication_id=following.publication_id,
                    document_id=request.document_id,
                    page_id=page_id,
                    run_id=campaign.run_id,
                ),
            )
        else:
            await publications.insert_history(
                uow.session,
                organization_id=org,
                request_id=request.id,
                publication_id=following.publication_id,
                event=publications.CHECK_FAILED,
                at=clock.now(),
                details={
                    "page_id": str(page_id),
                    "run_id": str(campaign.run_id),
                    "outcome": campaign.overall.value,
                },
            )
            await Notifier().notify(
                uow,
                FUTURE_PAGES_ACTOR,
                recipient=request.requested_by,
                kind=NEEDS_CORRECTION,
                object_type="publication_request",
                object_id=request.id,
                params={"page_id": str(page_id), "page_number": numbers.get(page_id)},
            )
        outcomes.append(FuturePageOutcome(request.id, page_id, campaign.run_id, ready))
    return outcomes


def _excluded_pages(items: Sequence[ScopeItem]) -> set[UUID]:
    return {
        item.page_id
        for item in items
        if item.excluded and item.item_type is ScopeItemType.PAGE and item.page_id is not None
    }
