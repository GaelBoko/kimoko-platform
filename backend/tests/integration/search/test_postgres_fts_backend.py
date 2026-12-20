"""`PostgresFtsBackend` against a real PostgreSQL (E9.1; INV-4, INV-5, INV-9, R1, R21, H-21).

Pages are archived by SQL the way the archiving does, and their recognised text is inserted in
`page_text` (the recognition itself is E6). Canaries: a word of a private page, of a draft of
another author, of another organisation, never reaches a viewer who may not read it, and the count
(`total_estimate`) does not move with them either.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import KimokoError
from kimoko.core.ids import new_id
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.tenancy import TenantContext
from kimoko.modules.documents.api import register_policies as register_documents_policies
from kimoko.modules.identity.api import SECOND_FACTOR
from kimoko.modules.search.api import (
    PostgresFtsBackend,
    SearchFilters,
    SearchPage,
    SearchRequest,
    SearchState,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _create
from tests.integration.documents.test_pages_api import _add
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canarie7"  # a word the stemmer leaves alone


async def _document(client: httpx.AsyncClient, title: str = "Fonds") -> str:
    created = await _create(client, "sub-ben", title=title)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def _page(
    client: httpx.AsyncClient,
    pg: KimokoPostgres,
    document: str,
    user: UUID | None,
    title: str,
    *texts: str,
    org: UUID = ORG_B,
    subject: str = "sub-ben",
    recognised: bool = True,
) -> str:
    """A page of a document with one text block per text; archived when `user` is given."""
    created = await _add(
        client, document, subject, org, title=title, blocks=[_text(t) for t in texts]
    )
    assert created.status_code == 201, created.text
    page = UUID(created.json()["id"])
    if user is None:
        return str(page)
    archive = new_id()
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await conn.execute(
                "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
                " media_type, size_bytes, sha256, encryption) VALUES ($1, $2, 'archive', $3,"
                " 'archival_rendition', 'application/pdf', 3, repeat('d', 64), 'page_dek')",
                archive, org, f"{org}/search-{archive}",
            )  # fmt: skip
            await conn.execute(
                "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1",
                UUID(document),
            )
            await conn.execute(
                "UPDATE app.page SET state = 'archived', draft_position = NULL,"
                " number = (SELECT next_page_number - 1 FROM app.document WHERE id = $2),"
                " sealed_hash = repeat('e', 64), archived_at = now(), archived_by = $3,"
                " archival_file_id = $4 WHERE id = $1",
                page, UUID(document), user, archive,
            )  # fmt: skip
            await conn.execute(
                "UPDATE app.document SET state = 'archived' WHERE id = $1", UUID(document)
            )
            if recognised:
                for block, plain in await conn.fetch(
                    "SELECT id, text_plain FROM app.block WHERE page_id = $1", page
                ):
                    await conn.execute(
                        "INSERT INTO app.page_text (id, organization_id, page_id, block_id,"
                        " engine, engine_version, plain_text) VALUES ($1, $2, $3, $4,"
                        " 'native-text', '1', $5)",
                        new_id(), org, page, block, plain,
                    )  # fmt: skip
    finally:
        await conn.close()
    return str(page)


async def _sql(pg: KimokoPostgres, org: UUID, sql: str, *args: object) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await conn.execute(sql, *args)
    finally:
        await conn.close()


@pytest.fixture
def backend(sessions: async_sessionmaker[AsyncSession]) -> PostgresFtsBackend:
    return PostgresFtsBackend(sessions)


def _viewer(
    people: dict[str, UUID], subject: str, role: str = "author", org: UUID = ORG_B
) -> AccessPolicy:
    registry = PolicyRegistry()
    register_documents_policies(registry)
    context = TenantContext.for_member(org, people[subject], [role], mfa=True)
    return AccessPolicy(context, registry, SECOND_FACTOR)


async def _find(
    backend: PostgresFtsBackend,
    viewer: AccessPolicy,
    text: str,
    *,
    limit: int = 20,
    after: Any = None,
    **filters: Any,
) -> SearchPage:
    request = SearchRequest(text, SearchFilters(**filters), limit, after)
    return await backend.search(request, viewer)


def _pages(found: SearchPage) -> list[str]:
    return [str(hit.page_id) for hit in found.items]


async def test_an_archived_page_is_found_by_a_word_whatever_its_accents_or_its_form(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    fonds = await _document(client, title="Mouyondzi")
    page = await _page(
        client, kimoko_postgres_at_head, fonds, people["sub-ben"], "Le marché de 1958",
        "Les marchés se tenaient chaque samedi à l'école du village.",
    )  # fmt: skip

    for word in ("marché", "marches", "ECOLE", "samedi village", '"chaque samedi"'):
        found = await _find(backend, _viewer(people, "sub-ben"), word)
        assert _pages(found) == [page], word

    hit = (await _find(backend, _viewer(people, "sub-ben"), "marché")).items[0]
    assert (hit.document_title, hit.page_title, hit.page_number) == (
        "Mouyondzi",
        "Le marché de 1958",
        1,
    )
    assert hit.page_state == "archived"
    assert hit.archived_at is not None
    assert "<mark>marchés</mark>" in hit.snippet
    assert [(h.word_start, h.word_end) for h in hit.highlights] == [(1, 2)]


async def test_a_snippet_is_escaped_and_holds_no_tag_but_mark(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    fonds = await _document(client)
    await _page(
        client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P",
        "<script>alert(1)</script> le marché <img src=x onerror=y>",
    )  # fmt: skip

    hit = (await _find(backend, _viewer(people, "sub-ben"), "marché")).items[0]

    assert "<script" not in hit.snippet
    assert "<img" not in hit.snippet
    assert "<mark>marché</mark>" in hit.snippet


async def test_nothing_comes_from_another_organisation_and_the_count_does_not_move(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    mine = await _document(client)
    await _page(client, pg, mine, people["sub-ben"], "Un", f"le {CANARY} des archives")
    before = await _find(backend, _viewer(people, "sub-fay", org=ORG_C), CANARY)
    # Fay's own documents are in C: Ben's canary is nowhere for her (INV-5, INV-9).
    assert before.items == ()
    assert before.total_estimate == 0
    ben = await _find(backend, _viewer(people, "sub-ben"), CANARY)
    assert ben.total_estimate == 1
    # An organisation without an archivist does not see through the role of another one.
    other = await _find(backend, _viewer(people, "sub-cleo", "archivist", ORG_C), CANARY)
    assert other.items == ()
    assert other.total_estimate == 0


async def test_the_draft_of_another_author_is_never_found_and_never_counted(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    fonds = await _document(client)  # Ben's
    await _page(client, pg, fonds, people["sub-ben"], "Archivée", "un texte commun archivé")
    draft = await _page(client, pg, fonds, None, "Brouillon", f"{CANARY} commun brouillon")

    for subject, role in (
        ("sub-ada", "author"),
        ("sub-cleo", "archivist"),
        ("sub-dan", "org_admin"),
    ):
        viewer = _viewer(people, subject, role)
        for state in SearchState:
            found = await _find(backend, viewer, CANARY, state=state)
            assert (found.items, found.total_estimate) == ((), 0), (subject, state)
        everything = await _find(backend, viewer, "commun", state=SearchState.ALL)
        assert len(everything.items) == 1
        assert everything.total_estimate == 1

    own = await _find(backend, _viewer(people, "sub-ben"), CANARY, state=SearchState.DRAFT)
    assert _pages(own) == [draft]
    assert own.items[0].page_state == "draft"
    assert own.items[0].page_number is None
    # The archived search (the default) never lists a draft, even the viewer's own (R1).
    assert (await _find(backend, _viewer(people, "sub-ben"), CANARY)).items == ()
    both = await _find(backend, _viewer(people, "sub-ben"), "commun", state=SearchState.ALL)
    assert len(both.items) == 2
    assert both.total_estimate == 2


async def test_restricted_documents_stay_with_their_author_and_the_archivists(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    open_doc, closed = await _document(client), await _document(client)
    await _page(client, pg, open_doc, people["sub-ben"], "Ouvert", f"{CANARY} ouvert")
    await _page(client, pg, closed, people["sub-ben"], "Fermé", f"{CANARY} fermé")
    await _sql(
        pg, ORG_B, "UPDATE app.document SET internal_visibility = 'restricted' WHERE id = $1",
        UUID(closed),
    )  # fmt: skip

    assert (await _find(backend, _viewer(people, "sub-ada"), CANARY)).total_estimate == 1  # H-21
    assert (await _find(backend, _viewer(people, "sub-ben"), CANARY)).total_estimate == 2
    assert (
        await _find(backend, _viewer(people, "sub-cleo", "archivist"), CANARY)
    ).total_estimate == 2
    assert (
        await _find(backend, _viewer(people, "sub-dan", "org_admin"), CANARY)
    ).total_estimate == 2


async def test_a_visitor_finds_nothing(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    fonds = await _document(client)
    await _page(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", f"{CANARY}")

    found = await _find(backend, _viewer(people, "sub-eve", "visitor"), CANARY)

    assert found.items == ()
    assert found.total_estimate == 0


async def test_only_the_current_text_is_searched(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    fonds = await _document(client)
    page = await _page(client, pg, fonds, people["sub-ben"], "P", "ancien texte lu")
    await _sql(
        pg, ORG_B, "UPDATE app.page_text SET is_current = false WHERE page_id = $1", UUID(page)
    )

    assert (await _find(backend, _viewer(people, "sub-ben"), "ancien")).items == ()


async def test_a_page_without_recognised_text_is_not_found(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    fonds = await _document(client)
    await _page(
        client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", "mot", recognised=False
    )

    assert (await _find(backend, _viewer(people, "sub-ben"), "mot")).items == ()


async def test_a_title_that_matches_lifts_the_page_and_a_page_shows_its_best_block(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    fonds = await _document(client)
    plain = await _page(client, pg, fonds, people["sub-ben"], "Lettre", "la rivière coule")
    titled = await _page(client, pg, fonds, people["sub-ben"], "La rivière", "la rivière coule")
    many = await _page(
        client, pg, fonds, people["sub-ben"], "Notes", "rien", "la rivière, la rivière, la rivière"
    )

    found = await _find(backend, _viewer(people, "sub-ben"), "rivière")

    assert _pages(found)[0] == titled
    assert sorted(_pages(found)) == sorted([plain, titled, many])  # one entry per page
    best = next(h for h in found.items if str(h.page_id) == many)
    assert "<mark>rivière</mark>" in best.snippet
    assert found.total_estimate == 3


@pytest.mark.parametrize("limit", [1, 2])
async def test_the_keyset_walks_through_the_ranking_without_a_gap_or_a_repeat(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
    limit: int,
):
    pg = kimoko_postgres_at_head
    fonds = await _document(client)
    for i in range(5):
        await _page(client, pg, fonds, people["sub-ben"], f"P{i}", "port " * (i % 3 + 1))
    viewer = _viewer(people, "sub-ben")
    full = _pages(await _find(backend, viewer, "port", limit=20))

    walked: list[str] = []
    after = None
    for _ in range(10):
        found = await _find(backend, viewer, "port", limit=limit, after=after)
        assert found.total_estimate == 5
        walked += _pages(found)
        after = found.next_after
        if after is None:
            break

    assert walked == full
    assert len(set(walked)) == 5


async def test_filters_narrow_by_document_and_by_period(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    pg = kimoko_postgres_at_head
    one, two = await _document(client), await _document(client)
    await _page(client, pg, one, people["sub-ben"], "A", "le fleuve")
    await _page(client, pg, two, people["sub-ben"], "B", "le fleuve")
    viewer = _viewer(people, "sub-ben")

    only = await _find(backend, viewer, "fleuve", document_id=UUID(one))
    assert [h.document_id for h in only.items] == [UUID(one)]
    assert only.total_estimate == 1
    # A document the viewer cannot read is no filter that opens it (INV-4).
    foreign = await _find(backend, _viewer(people, "sub-ada"), "fleuve", document_id=UUID(one))
    assert foreign.total_estimate == 1  # Ada reads archived `org` documents (H-21)
    await _sql(
        pg, ORG_B, "UPDATE app.document SET internal_visibility = 'restricted' WHERE id = $1",
        UUID(one),
    )  # fmt: skip
    hidden = await _find(backend, _viewer(people, "sub-ada"), "fleuve", document_id=UUID(one))
    assert hidden.items == ()
    assert hidden.total_estimate == 0


@pytest.mark.parametrize("text", ["", "   ", "x" * 201])
async def test_an_invalid_query_is_refused(
    people: dict[str, UUID], backend: PostgresFtsBackend, text: str
):
    with pytest.raises(KimokoError):
        await _find(backend, _viewer(people, "sub-ben"), text)


async def test_the_query_survives_hostile_syntax(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    backend: PostgresFtsBackend,
):
    fonds = await _document(client)
    await _page(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", "le marché")
    viewer = _viewer(people, "sub-ben")

    for hostile in ("'; DROP TABLE app.page; --", "marché & | ! ( <->", '"', "a:*b", "%%%"):
        await _find(backend, viewer, hostile)  # never an error
        await _find(backend, viewer, hostile, state=SearchState.ALL)
