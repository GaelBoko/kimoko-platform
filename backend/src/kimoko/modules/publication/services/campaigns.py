"""A campaign of checks on a publication request (E10.3a; DOMAIN_MODEL.md §9.12; INV-3, INV-11,
INV-12; DB-17, DB-27).

`run_campaign` runs in the transaction of the caller (E10.3b: the task that follows `authorize`):
it resolves the scope as it is now, gathers the facts the rules read, evaluates every active
policy, writes the run and its results, closes the run and journals `PUBLICATION_CHECKED` (counts
only). It returns the state the request should move to; moving it is the caller's, since the
transition belongs with the action that started the campaign.

The rules that read the files (`integrity.hash`, `security.formats`, `hidden_metadata.strip`,
E10.3c2) need an `examiner` (the seal verification, with the store and the keys of the worker);
without one they are `skipped`, never passed (INV-11).

A scope that no longer resolves is not an error here: it is what `integrity.archived` and
`consent.sacred` report, so the author sees it as a result.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.events import Outbox
from kimoko.modules.archiving.api import ExaminedPage
from kimoko.modules.documents.api import read_block_texts, read_scope_catalog
from kimoko.modules.ingestion.api import read_recognized_texts
from kimoko.modules.provenance.api import consents as consent_repository
from kimoko.modules.provenance.api import is_valid
from kimoko.modules.publication.domain.checking import (
    ENGINE_VERSION,
    BlockFact,
    CheckContext,
    ConsentFact,
    EvaluatedResult,
    FileExamination,
    FileFact,
    PageExamination,
    PageQualityFact,
    TextFact,
    evaluate,
    next_state,
    overall_outcome,
)
from kimoko.modules.publication.domain.checks import CheckOutcome
from kimoko.modules.publication.domain.inspection import Inspection, inspect
from kimoko.modules.publication.domain.request_state import RequestState, require_transition
from kimoko.modules.publication.domain.rules import REGISTRY
from kimoko.modules.publication.domain.scope import ScopeItem
from kimoko.modules.publication.events import PublicationReady
from kimoko.modules.publication.repositories import checks, requests
from kimoko.modules.publication.repositories.policies import read_active_policies
from kimoko.modules.publication.repositories.requests import RequestRecord
from kimoko.modules.publication.services.requests import resolve_items
from kimoko.modules.storage.api import file_records

__all__ = ["CampaignOutcome", "PageExaminer", "complete_campaign", "run_campaign"]


class PageExaminer(Protocol):
    """Hashes the files of an archived page again and lets `inspect` read their clear bytes: the
    seal verification of `archiving`, which holds the store and the keys."""

    async def examine(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        inspect: Callable[[bytes], Inspection],
    ) -> ExaminedPage[Inspection] | None: ...


@dataclass(frozen=True, slots=True)
class CampaignOutcome:
    run_id: UUID
    overall: CheckOutcome
    next_state: RequestState
    results: tuple[EvaluatedResult, ...]


def _ids(extension: object) -> tuple[UUID, ...]:
    return tuple(UUID(str(value)) for value in (extension if isinstance(extension, list) else []))


async def run_campaign(
    uow: UnitOfWork,
    actor: AuditActor,
    request: RequestRecord,
    items: Sequence[ScopeItem],
    *,
    page_id: UUID | None = None,
    run_id: UUID | None = None,
    examiner: PageExaminer | None = None,
) -> CampaignOutcome:
    """`run_id`: the run `authorize` or `recheck` already opened, to fill; None opens one."""
    organization_id = request.organization_id
    catalog = await read_scope_catalog(uow, organization_id, request.document_id)
    page_ids: tuple[UUID, ...] = ()
    kept: set[UUID] = set()
    unarchived_pages: tuple[UUID, ...] = ()
    unarchived_blocks: tuple[UUID, ...] = ()
    forbidden: tuple[UUID, ...] = ()
    try:
        resolution = resolve_items(items, catalog)
        page_ids, kept = resolution.page_ids, set(resolution.block_ids)
    except KimokoError as refused:
        if refused.code is ErrorCode.SCOPE_NOT_ARCHIVED:
            unarchived_pages = _ids(refused.extensions.get("page_ids"))
            unarchived_blocks = _ids(refused.extensions.get("block_ids"))
        elif refused.code is ErrorCode.SACRED_NOT_PUBLISHABLE:
            forbidden = _ids(refused.extensions.get("block_ids"))
        else:
            raise
    now = clock.now()
    today = now.date()
    records = await consent_repository.of_pages(uow.session, organization_id, page_ids)
    covered = set(page_ids)
    kept_blocks = [b for b in catalog.blocks if b.id in kept]
    file_ids = [b.file_id for b in kept_blocks if b.file_id is not None]
    file_ids += [
        p.archival_file_id for p in catalog.pages if p.id in covered and p.archival_file_id
    ]
    stored = await file_records(uow, organization_id, file_ids)
    recognized = await read_recognized_texts(uow, organization_id, page_ids)
    typed = await read_block_texts(uow, organization_id, [b.id for b in kept_blocks])
    by_block: dict[UUID, list[str]] = {}
    for r in recognized:
        if r.block_id in kept:
            by_block.setdefault(r.block_id, []).append(r.plain_text)
    for block_id, content in typed.items():
        by_block.setdefault(block_id, []).append(content)
    texts = [TextFact(block_id, "\n".join(parts)) for block_id, parts in by_block.items()]
    qualities = [
        PageQualityFact(
            page_id,
            sum(1 for b in catalog.blocks if b.page_id == page_id),
            min(
                (
                    r.quality_score
                    for r in recognized
                    if r.page_id == page_id and r.quality_score is not None
                ),
                default=None,
            ),
        )
        for page_id in page_ids
    ]
    examinations: tuple[PageExamination, ...] | None = None
    if examiner is not None:
        examinations = tuple([await _examine(examiner, uow, organization_id, p) for p in page_ids])
    context = CheckContext(
        request_id=request.id,
        today=today,
        license=request.options.license,
        page_ids=page_ids,
        blocks=tuple(
            BlockFact(b.id, b.page_id, b.sensitivity, b.unsourced)
            for b in catalog.blocks
            if b.id in kept
        ),
        unarchived_page_ids=unarchived_pages,
        unarchived_block_ids=unarchived_blocks,
        forbidden_block_ids=forbidden,
        files=tuple(FileFact(f.id, f.media_type, f.scan_state.value) for f in stored.values()),
        texts=tuple(texts),
        page_qualities=tuple(qualities),
        examinations=examinations,
        consents=tuple(
            ConsentFact(
                page_id=c.page_id,
                block_id=c.block_id,
                consent_type=c.consent_type,
                scope=c.scope,
                has_proof=c.proof_file_id is not None,
                valid=is_valid(c.revoked_at, c.expires_at, today),
            )
            for c in records
        ),
    )
    policies = await read_active_policies(uow.session, request.organization_id)
    results = evaluate(policies, context, REGISTRY)
    overall = overall_outcome(results, policies)
    state = next_state(results, policies)

    if run_id is None:
        run_id = await checks.insert_run(
            uow.session,
            organization_id=organization_id,
            request_id=request.id,
            page_id=page_id,
            at=now,
            engine_version=ENGINE_VERSION,
        )
    await checks.insert_results(uow.session, organization_id, run_id, results)
    await checks.finish_run(uow.session, organization_id, run_id, at=clock.now(), outcome=overall)
    tally = Counter(r.finding.outcome.value for r in results)
    await AuditLog().append(
        uow,
        actor,
        AuditOperation.PUBLICATION_CHECKED,
        "publication_request",
        request.id,
        {
            "run_id": str(run_id),
            "outcome": overall.value,
            "results": len(results),
            **{f"n_{outcome}": count for outcome, count in sorted(tally.items())},
        },
    )
    return CampaignOutcome(run_id, overall, state, tuple(results))


async def _examine(
    examiner: PageExaminer, uow: UnitOfWork, organization_id: UUID, page_id: UUID
) -> PageExamination:
    try:
        found = await examiner.examine(uow, organization_id, page_id, inspect)
    except KimokoError:  # an archived page without its seal: the rule says `error`, the run ends
        found = None
    if found is None:
        return PageExamination(page_id, examined=False, sealed=False)
    return PageExamination(
        page_id,
        examined=True,
        sealed=found.sealed,
        files=tuple(
            FileExamination(f.file_id, f.media_type, f.role, f.outcome, f.inspection)
            for f in found.files
        ),
    )


async def complete_campaign(
    uow: UnitOfWork,
    actor: AuditActor,
    organization_id: UUID,
    request_id: UUID,
    run_id: UUID,
    *,
    examiner: PageExaminer | None = None,
) -> CampaignOutcome | None:
    """The handler of `PublicationAuthorized` and `PublicationRecheckRequested`: fills the open run
    and moves the request out of `checking`. None when the request is no longer there to check."""
    request = await requests.read(uow.session, organization_id, request_id, lock=True)
    if request is None or request.state is not RequestState.CHECKING:
        return None
    items = await requests.list_scope(uow.session, organization_id, request_id)
    outcome = await run_campaign(uow, actor, request, items, run_id=run_id, examiner=examiner)
    require_transition(request.state, outcome.next_state)
    await requests.set_state(
        uow.session, organization_id, request_id, outcome.next_state, at=clock.now()
    )
    if outcome.next_state is RequestState.READY:  # the publisher takes over (E11.3b, ADR 0072)
        await Outbox().add(
            uow,
            actor,
            PublicationReady(
                request_id=request_id, document_id=request.document_id, run_id=outcome.run_id
            ),
        )
    return outcome
