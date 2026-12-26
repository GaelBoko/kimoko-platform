"""A person decides on a blocked future page (R15, H-03; E11.7c, ADR 0081).

A future page whose campaign is not ready is not published; the request stays `published`
(ADR 0079). Three uses, all under the rights of `authorize`, in the caller's transaction with the
request locked by `RequestService`:

- `future_page_views`: where each future page stands (its latest campaign, for `GET
  /publication-requests/{id}`): `checking`, `blocked`, `ready` or `published`;
- `override_page_result`: lift an `uncertain` blocking result of the latest finished campaign of
  the page (INV-11: `failed`, `error`, `skipped` never). If that campaign is then ready,
  `PublicationPageReady` sends the page to the publisher (E11.7b); the request does not move;
- `open_page_recheck`: a new campaign of a blocked page, filled by the handler of
  `PublicationPageRecheckRequested` (the rules read files: never in the HTTP request).

The history keeps `CHECK_OVERRIDDEN` with who decided; the journal keeps identifiers, the rule
code and the length of the reason, never its text nor any content (DB-17).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import ScopeCatalog, read_scope_catalog
from kimoko.modules.identity.api import organization_settings
from kimoko.modules.publication.domain.checking import ENGINE_VERSION
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.future_pages import (
    FuturePageState,
    auto_publish_enabled,
    follows_whole_document,
    future_page_state,
    recheck_refusal,
)
from kimoko.modules.publication.domain.override import OverrideTarget, decide_page_override
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType
from kimoko.modules.publication.events import (
    PublicationPageReady,
    PublicationPageRecheckRequested,
)
from kimoko.modules.publication.repositories import checks, publications, requests
from kimoko.modules.publication.repositories.checks import LastRun, ResultRecord
from kimoko.modules.publication.repositories.policies import read_active_policies
from kimoko.modules.publication.repositories.requests import RequestRecord

__all__ = [
    "FuturePageView",
    "PageOverride",
    "PageRecheckStarted",
    "future_page_views",
    "open_page_recheck",
    "override_page_result",
]


@dataclass(frozen=True, slots=True)
class FuturePageView:
    page_id: UUID
    number: int | None
    state: FuturePageState
    last_run: LastRun
    ready: bool  # that campaign lets the page through (INV-11)


@dataclass(frozen=True, slots=True)
class PageOverride:
    """A result of the campaign of a future page lifted; `page_ready` when the page now goes to
    the publisher."""

    user_id: UUID
    at: datetime
    page_ready: bool


@dataclass(frozen=True, slots=True)
class PageRecheckStarted:
    request_id: UUID
    page_id: UUID
    run_id: UUID
    state: FuturePageState


async def _blocking(uow: UnitOfWork, org: UUID) -> set[str]:
    active = await read_active_policies(uow.session, org)
    return {p.code for p in active if p.severity is Severity.BLOCKING}


async def future_page_views(
    uow: UnitOfWork, record: RequestRecord, catalog: ScopeCatalog | None
) -> tuple[FuturePageView, ...]:
    """The future pages of the request that have a campaign of their own, by number."""
    org = record.organization_id
    runs = await checks.last_page_runs(uow.session, org, record.id)
    if not runs:
        return ()
    blocking = await _blocking(uow, org)
    publication_id = await publications.publication_of_request(uow.session, org, record.id)
    published = (
        await publications.published_pages(uow.session, org, publication_id)
        if publication_id is not None
        else set()
    )
    numbers = {p.id: p.number for p in catalog.pages} if catalog else {}
    views = []
    for page_id, run in runs.items():
        ready = run.ready(blocking)
        state = future_page_state(
            published=page_id in published, finished=run.finished_at is not None, ready=ready
        )
        views.append(FuturePageView(page_id, numbers.get(page_id), state, run, ready))
    return tuple(sorted(views, key=lambda v: (v.number is None, v.number or 0, str(v.page_id))))


async def override_page_result(
    uow: UnitOfWork,
    policy: AccessPolicy,
    record: RequestRecord,
    page_id: UUID,
    result_id: UUID,
    found: ResultRecord,
    reason: str,
) -> PageOverride:
    """Lift a result of the campaign of a future page (the request locked by the caller)."""
    org = record.organization_id
    last = await checks.read_last_page_run(uow.session, org, record.id, page_id)
    in_latest = (
        last is not None
        and last.finished_at is not None
        and any(r.id == result_id for r in last.results)
    )
    publication_id = await publications.online_publication(uow.session, org, record.id)
    decide_page_override(
        OverrideTarget(found.outcome, found.severity, found.lifted, in_latest),
        record.state,
        publication_online=publication_id is not None,
    )
    assert publication_id is not None  # checked by `decide_page_override`
    user_id = policy.context.user_id
    assert user_id is not None  # `publication.authorize` is a member's right
    now = clock.now()
    if not await checks.lift_result(
        uow.session, org, result_id, by=user_id, at=now, reason=reason
    ):  # lifted meanwhile; the lock on the request makes this a safety net
        raise KimokoError(ErrorCode.CHECK_NOT_OVERRIDABLE, extensions={"reason": "already_lifted"})
    after = await checks.read_last_page_run(uow.session, org, record.id, page_id)
    assert after is not None  # it was there before the lifting
    page_ready = after.ready(await _blocking(uow, org))
    actor = AuditActor.of(policy.context)
    await publications.insert_history(
        uow.session,
        organization_id=org,
        request_id=record.id,
        publication_id=publication_id,
        event=publications.CHECK_OVERRIDDEN,
        at=now,
        details={
            "page_id": str(page_id),
            "run_id": str(after.id),
            "result_id": str(result_id),
            "policy_code": found.policy_code,
            "page_ready": page_ready,
        },
        actor_id=user_id,
    )
    if page_ready:  # the publisher adds the page (E11.7b, ADR 0080)
        await Outbox().add(
            uow,
            actor,
            PublicationPageReady(
                request_id=record.id,
                publication_id=publication_id,
                document_id=record.document_id,
                page_id=page_id,
                run_id=after.id,
            ),
        )
    await AuditLog().append(
        uow,
        actor,
        AuditOperation.PUBLICATION_CHECK_OVERRIDDEN,
        "publication_request",
        record.id,
        {
            "result_id": str(result_id),
            "run_id": str(after.id),
            "page_id": str(page_id),
            "policy_code": found.policy_code,
            "reason_length": len(reason),
            "from_state": record.state.value,
            "to_state": record.state.value,  # the request does not move (ADR 0079)
            "page_ready": page_ready,
        },
    )
    return PageOverride(user_id, now, page_ready)


async def open_page_recheck(
    uow: UnitOfWork, policy: AccessPolicy, record: RequestRecord, page_id: UUID
) -> PageRecheckStarted:
    """A new campaign of a blocked future page (the request locked by the caller). `404` for a
    page that is not in the document; `409 PUBLICATION_INVALID_TRANSITION` otherwise, with
    `extensions.reason` when the request is published."""
    org = record.organization_id
    catalog = await read_scope_catalog(uow, org, record.document_id)
    page = next((p for p in catalog.pages if p.id == page_id), None)
    if page is None:
        raise NotFoundError()
    publication_id = await publications.online_publication(uow.session, org, record.id)
    if record.state is not RequestState.PUBLISHED or publication_id is None:
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": record.state.value, "to": "recheck_page"},
        )
    items = await requests.list_scope(uow.session, org, record.id)
    follows = follows_whole_document(
        items, include_future_pages=record.options.include_future_pages
    ) and auto_publish_enabled(await organization_settings(uow, org))
    last = await checks.read_last_page_run(uow.session, org, record.id, page_id)
    published = page_id in await publications.published_pages(uow.session, org, publication_id)
    state = _state(last, published=published, blocking=await _blocking(uow, org))
    refusal = recheck_refusal(
        follows=follows,
        state=state,
        archived=page.state == "archived",
        excluded=page_id in _excluded_pages(items),
    )
    if refusal is not None:
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION, extensions={"reason": refusal.value}
        )
    run_id = await checks.insert_run(
        uow.session,
        organization_id=org,
        request_id=record.id,
        page_id=page_id,
        at=clock.now(),
        engine_version=ENGINE_VERSION,
    )
    await Outbox().add(
        uow,
        AuditActor.of(policy.context),
        PublicationPageRecheckRequested(
            request_id=record.id,
            publication_id=publication_id,
            document_id=record.document_id,
            page_id=page_id,
            run_id=run_id,
        ),
    )
    return PageRecheckStarted(record.id, page_id, run_id, FuturePageState.CHECKING)


def _state(last: LastRun | None, *, published: bool, blocking: set[str]) -> FuturePageState | None:
    if published:
        return FuturePageState.PUBLISHED
    if last is None:
        return None  # never a future page of this request
    return future_page_state(
        published=False, finished=last.finished_at is not None, ready=last.ready(blocking)
    )


def _excluded_pages(items: Sequence[ScopeItem]) -> set[UUID]:
    return {
        item.page_id
        for item in items
        if item.excluded and item.item_type is ScopeItemType.PAGE and item.page_id is not None
    }
