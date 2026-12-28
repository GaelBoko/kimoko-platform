"""`PublicationRequestService` against a real PostgreSQL (E10.2a; P5; INV-3, INV-5, INV-6, INV-12).

The endpoints come with E10.2b: the service is driven directly, with the rights of real members.
Pages are archived by SQL the way the archiving does; their blocks come from the documents API.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.tenancy import TenantContext
from kimoko.modules.documents.api import register_policies as register_documents_policies
from kimoko.modules.identity.api import SECOND_FACTOR
from kimoko.modules.publication.api import (
    PublicationRequestService,
    RequestOptions,
    RequestState,
    ScopeItem,
    ScopeItemType,
    ScopeWarning,
    register_policies,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.withdrawals import withdraw_page
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _create
from tests.integration.documents.test_pages_api import _add
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canarie10"
OPTIONS = RequestOptions(public_title="Mouyondzi, mémoire du village")
WHOLE = ScopeItem(ScopeItemType.DOCUMENT)


class World:
    """A document of Ben (author of B) and the means to read the database as its owner."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        pg: KimokoPostgres,
        people: dict[str, UUID],
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self.client, self.pg, self.people = client, pg, people
        self.sessions = sessions
        self.service = PublicationRequestService(sessions)
        self.document = UUID("00000000-0000-0000-0000-000000000000")
        self.rendition_scan = "clean"  # what the scan said of the PDF/A of the next archived page

    async def start(self) -> None:
        created = await _create(self.client, "sub-ben", title="Mouyondzi")
        assert created.status_code == 201, created.text
        self.document = UUID(created.json()["id"])

    def policy(
        self, subject: str = "sub-ben", role: str = "author", org: UUID = ORG_B
    ) -> AccessPolicy:
        registry = PolicyRegistry()
        register_documents_policies(registry)
        register_policies(registry)
        context = TenantContext.for_member(org, self.people[subject], [role], mfa=True)
        return AccessPolicy(context, registry, SECOND_FACTOR)

    async def page(self, *blocks: dict[str, Any], archived: bool = True) -> tuple[UUID, list[UUID]]:
        """A page with these blocks (the order is kept); archived unless `archived` is false."""
        created = await _add(
            self.client, str(self.document), title="P", blocks=list(blocks) or [_text("x")]
        )
        assert created.status_code == 201, created.text
        page = UUID(created.json()["id"])
        conn = await owner_connection(self.pg)
        try:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
                if archived:
                    await self._archive(conn, page)
                block_ids = [
                    r[0]
                    for r in await conn.fetch(
                        "SELECT id FROM app.block WHERE page_id = $1 ORDER BY position", page
                    )
                ]
        finally:
            await conn.close()
        return page, block_ids

    async def _archive(self, conn: Any, page: UUID) -> None:
        file_id = new_id()
        await conn.execute(
            "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
            " media_type, size_bytes, sha256, encryption, scan_state) VALUES ($1, $2, 'archive',"
            " $3, 'archival_rendition', 'application/pdf', 3, repeat('d', 64), 'page_dek',"
            " $4::text::app.scan_state)",
            file_id, ORG_B, f"{ORG_B}/pub-{file_id}", self.rendition_scan,
        )  # fmt: skip
        await conn.execute(
            "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1",
            self.document,
        )
        await conn.execute(
            "UPDATE app.page SET state = 'archived', draft_position = NULL,"
            " number = (SELECT next_page_number - 1 FROM app.document WHERE id = $2),"
            " sealed_hash = repeat('e', 64), archived_at = now(), archived_by = $3,"
            " archival_file_id = $4 WHERE id = $1",
            page, self.document, self.people["sub-ben"], file_id,
        )  # fmt: skip
        await conn.execute(
            "UPDATE app.document SET state = 'archived'"
            " WHERE id = $1 AND state = 'in_construction'",
            self.document,
        )

    async def sql(self, sql: str, *args: object) -> list[Any]:
        conn = await owner_connection(self.pg)
        try:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
                return list(await conn.fetch(sql, *args))
        finally:
            await conn.close()

    async def withdraw(self, page: UUID) -> None:
        """Withdraw an archived page as the service does (H-02, `trg_page_withdrawn_approved`)."""
        conn = await owner_connection(self.pg)
        try:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
                await withdraw_page(conn, page)
        finally:
            await conn.close()


@pytest.fixture
async def world(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
) -> World:
    built = World(client, kimoko_postgres_at_head, people, sessions)
    await built.start()
    return built


def _page_item(page: UUID, *, excluded: bool = False) -> ScopeItem:
    return ScopeItem(ScopeItemType.PAGE, page_id=page, excluded=excluded)


def _block_item(block: UUID, *, excluded: bool = False) -> ScopeItem:
    return ScopeItem(ScopeItemType.BLOCK, block_id=block, excluded=excluded)


async def _refused(call: Any) -> KimokoError:
    with pytest.raises(KimokoError) as refused:
        await call
    return refused.value


async def test_a_request_is_created_in_draft_with_its_scope_resolved(world: World):
    one, _ = await world.page(_text("ouvert"), _text(CANARY))
    two, (open_block, sacred, restricted) = await world.page(
        _text("autre"),
        _text("sacré", sensitivity="sacred"),
        _text("réservé", sensitivity="restricted"),
    )
    await world.page(_text("brouillon"), archived=False)

    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )

    assert view.request.state is RequestState.DRAFT
    assert view.request.document_id == world.document
    assert view.request.options.public_title == "Mouyondzi, mémoire du village"
    assert view.resolution is not None
    assert view.resolution.page_ids == (one, two)
    assert sacred not in view.resolution.block_ids
    assert restricted not in view.resolution.block_ids
    assert open_block in view.resolution.block_ids
    assert view.resolution.warnings == {
        ScopeWarning.UNSOURCED_BLOCKS: 3,
        ScopeWarning.SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT: 2,
    }
    assert len(await world.sql("SELECT 1 FROM app.publication_scope_item")) == 1


async def test_the_resolution_is_recomputed_at_each_read(world: World):
    first, _ = await world.page(_text("un"))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )
    second, _ = await world.page(_text("deux"))  # archived after the request was made

    read = await world.service.get(world.policy(), view.request.id)

    assert read.resolution is not None
    assert read.resolution.page_ids == (first, second)
    assert read.scope == (WHOLE,)  # the stored scope is still what was asked


async def test_a_page_withdrawn_since_does_not_break_the_read(world: World):
    keep, _ = await world.page(_text("un"))
    gone, _ = await world.page(_text("deux"))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE, _page_item(gone)], options=OPTIONS
    )
    await world.withdraw(gone)

    read = await world.service.get(world.policy(), view.request.id)

    assert read.resolution is None
    assert read.scope_error is ErrorCode.SCOPE_NOT_ARCHIVED
    assert keep != gone


async def test_a_draft_a_sacred_block_or_a_stranger_in_the_scope_is_refused_and_nothing_is_kept(
    world: World,
):
    _, (sacred,) = await world.page(_text("sacré", sensitivity="sacred"))
    draft, (draft_block,) = await world.page(_text("brouillon"), archived=False)

    for item, code in (
        (_page_item(draft), ErrorCode.SCOPE_NOT_ARCHIVED),
        (_block_item(draft_block), ErrorCode.SCOPE_NOT_ARCHIVED),
        (_block_item(sacred), ErrorCode.SACRED_NOT_PUBLISHABLE),
        (_page_item(new_id()), ErrorCode.VALIDATION_ERROR),
        (_block_item(new_id()), ErrorCode.VALIDATION_ERROR),
    ):
        refused = await _refused(
            world.service.create(
                world.policy(), world.document, scope=[WHOLE, item], options=OPTIONS
            )
        )
        assert refused.code is code, item
    assert await world.sql("SELECT 1 FROM app.publication_request") == []


async def test_a_scope_needs_exactly_one_document_item_and_valid_options(world: World):
    await world.page(_text("un"))
    for scope in ([], [WHOLE, WHOLE]):
        refused = await _refused(
            world.service.create(world.policy(), world.document, scope=scope, options=OPTIONS)
        )
        assert refused.code is ErrorCode.VALIDATION_ERROR
    for bad in (
        RequestOptions(public_title="  "),
        RequestOptions(public_title="t", download_terms="everything"),
    ):
        refused = await _refused(
            world.service.create(world.policy(), world.document, scope=[WHOLE], options=bad)
        )
        assert refused.code is ErrorCode.VALIDATION_ERROR


@pytest.mark.parametrize(
    ("subject", "role", "org"),
    [
        ("sub-ada", "author", ORG_B),  # another author, who reads the archived document (H-21)
        ("sub-cleo", "archivist", ORG_B),
        ("sub-dan", "org_admin", ORG_B),
        ("sub-eve", "visitor", ORG_B),
        ("sub-fay", "author", ORG_C),  # another organisation
    ],
)
async def test_only_the_author_of_the_document_asks_and_anyone_else_gets_a_404(
    world: World, subject: str, role: str, org: UUID
):
    await world.page(_text("un"))
    mine = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )
    other = world.policy(subject, role, org)

    for call in (
        world.service.create(other, world.document, scope=[WHOLE], options=OPTIONS),
        world.service.update(other, mine.request.id, options=OPTIONS),
        world.service.submit(other, mine.request.id),
        world.service.cancel(other, mine.request.id),
    ):
        assert (await _refused(call)).code is ErrorCode.NOT_FOUND
    if role == "org_admin":  # who may authorise reads the request (ADR 0061)
        assert (await world.service.get(other, mine.request.id)).can_authorize
    else:
        assert (
            await _refused(world.service.get(other, mine.request.id))
        ).code is ErrorCode.NOT_FOUND
    assert len(await world.sql("SELECT 1 FROM app.publication_request")) == 1


async def test_the_scope_and_the_options_change_while_the_request_is_a_draft(world: World):
    first, _ = await world.page(_text("un"))
    second, _ = await world.page(_text("deux"))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )

    changed = await world.service.update(
        world.policy(),
        view.request.id,
        scope=[WHOLE, _page_item(second)],
        options=RequestOptions(public_title="Autre titre", license="CC-BY-NC-4.0"),
    )

    assert changed.resolution is not None
    assert changed.resolution.page_ids == (second,)
    assert changed.request.options.public_title == "Autre titre"
    assert changed.request.options.license == "CC-BY-NC-4.0"
    assert len(await world.sql("SELECT 1 FROM app.publication_scope_item")) == 2
    assert first != second


async def test_submit_freezes_the_scope_and_journals_with_identifiers_only(world: World):
    page, _ = await world.page(_text(CANARY))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )

    sent = await world.service.submit(world.policy(), view.request.id)

    assert sent.request.state is RequestState.AWAITING_AUTHORIZATION
    assert sent.resolution is not None
    assert sent.resolution.page_ids == (page,)
    for call in (
        world.service.update(world.policy(), view.request.id, scope=[WHOLE], options=OPTIONS),
        world.service.update(world.policy(), view.request.id, options=OPTIONS),
        world.service.submit(world.policy(), view.request.id),
    ):
        assert (await _refused(call)).code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    journal = await world.sql(
        "SELECT operation, details::text FROM app.audit_log WHERE object_id = $1 ORDER BY seq",
        view.request.id,
    )
    assert [row[0] for row in journal] == ["PUBLICATION_REQUESTED", "PUBLICATION_SUBMITTED"]
    events = await world.sql(
        "SELECT event_type, payload::text FROM app.outbox_event WHERE aggregate_id = $1",
        view.request.id,
    )
    assert [row[0] for row in events] == ["PublicationRequestSubmitted"]
    for _, text in [*journal, *events]:  # INV-6, INV-9: no content, no title, in what is kept
        assert CANARY not in text
        assert "Mouyondzi" not in text


async def test_a_scope_that_covers_no_page_is_not_submitted(world: World):
    page, _ = await world.page(_text("un"))
    view = await world.service.create(
        world.policy(),
        world.document,
        scope=[WHOLE, _page_item(page, excluded=True)],
        options=OPTIONS,
    )

    refused = await _refused(world.service.submit(world.policy(), view.request.id))

    assert refused.code is ErrorCode.VALIDATION_ERROR
    assert (await world.service.get(world.policy(), view.request.id)).request.state is (
        RequestState.DRAFT
    )


async def test_a_page_withdrawn_before_the_submission_stops_it(world: World):
    gone, _ = await world.page(_text("un"))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE, _page_item(gone)], options=OPTIONS
    )
    await world.withdraw(gone)

    refused = await _refused(world.service.submit(world.policy(), view.request.id))

    assert refused.code is ErrorCode.SCOPE_NOT_ARCHIVED


@pytest.mark.parametrize("submitted", [False, True])
async def test_a_request_is_cancelled_from_draft_or_from_awaiting_authorization(
    world: World, submitted: bool
):
    await world.page(_text("un"))
    view = await world.service.create(
        world.policy(), world.document, scope=[WHOLE], options=OPTIONS
    )
    if submitted:
        await world.service.submit(world.policy(), view.request.id)

    cancelled = await world.service.cancel(world.policy(), view.request.id)

    assert cancelled.request.state is RequestState.CANCELLED
    for call in (
        world.service.cancel(world.policy(), view.request.id),
        world.service.submit(world.policy(), view.request.id),
        world.service.update(world.policy(), view.request.id, options=OPTIONS),
    ):
        assert (await _refused(call)).code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    journal = await world.sql(
        "SELECT operation FROM app.audit_log WHERE object_id = $1 ORDER BY seq", view.request.id
    )
    assert journal[-1][0] == "PUBLICATION_CANCELLED"
    events = await world.sql(
        "SELECT event_type FROM app.outbox_event WHERE aggregate_id = $1 ORDER BY occurred_at",
        view.request.id,
    )
    assert events[-1][0] == "PublicationRequestCancelled"
