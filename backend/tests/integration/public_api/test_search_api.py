"""Public search (E11.4c; API_SPECIFICATION.md §10.1, P9; ADR 0076), read as `public_reader`
from a real `kimoko_public`.

`pub` is written as `publisher_writer` with the publisher's own writes. A canary sits in every
place the public must never reach through the search: a suspended publication (its entries stay),
an expired one (its entries stay until its withdrawal), a withdrawn one and a withdrawn page's
notice (INV-9). It never appears in a result, a snippet or `total_estimate`.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr

from kimoko import main_public_api
from kimoko.core import db
from kimoko.core.clock import FrozenClock, use_clock
from kimoko.core.config import RateLimits
from kimoko.core.pagination import CursorCodec
from kimoko.modules.publication.publisher.repositories.public_zone import (
    withdraw_publication,
    write_publication,
)
from kimoko.modules.publication.publisher.rows import (
    PublicationContent,
    PubOaiRecord,
    PubOrganization,
    PubPage,
    PubPublication,
)
from kimoko.public_api.repositories import search as search_repository

pytestmark = pytest.mark.docker

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
ARCHIVED = datetime(2026, 11, 23, 10, 14, 3, tzinfo=UTC)
CANARY = "CANARYSEARCH7319QZ"
KEY = b"s" * 32
PREFIX = "/public/v1"
SEARCH = f"{PREFIX}/search"
PORTAL = "https://portail.example"
SHA = "a" * 64
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

ORG_S = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000e001"), slug="fonds-s", name="S")
ORG_T = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000e002"), slug="fonds-t", name="T")


def _pub_id(n: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-00000000f{n:03d}")


def _page_id(publication: int, number: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-{publication:04d}{number:08d}")


def _page(publication: int, slug: str, number: int, text: str, **extra: Any) -> PubPage:
    return PubPage(
        id=_page_id(publication, number),
        number=number,
        archived_at=ARCHIVED,
        citation=f"{slug}, page {number}, archivée le 23/11/2026",
        public_identifier=f"x/{slug}/p/{number}",
        is_partial=False,
        public_text=text,
        public_sha256=SHA,
        **extra,
    )


def _content(
    n: int, org: PubOrganization, slug: str, title: str, pages: tuple[PubPage, ...], **extra: Any
) -> PublicationContent:
    return PublicationContent(
        organization=org,
        publication=PubPublication(
            id=_pub_id(n),
            organization_id=org.id,
            slug=slug,
            title=title,
            published_at=NOW,
            download_terms="view_only",
            public_page_count=len(pages),
            **extra,
        ),
        pages=pages,
        oai_record=PubOaiRecord(
            identifier=f"oai:kimoko.test:{org.slug}/{slug}", set_spec=org.slug, metadata_dc={}
        ),
    )


DELTA = _content(
    1,
    ORG_S,
    "delta",
    "Archives du delta",
    (
        _page(
            1,
            "delta",
            1,
            "Le marché du samedi réunissait les pêcheurs du fleuve",
            title="Le marché",
            page_date_start=date(1958, 3, 1),
            date_precision="day",
        ),
        _page(1, "delta", 2, "Les pirogues arrivaient à l'aube", page_date_start=date(1962, 1, 1)),
        _page(1, "delta", 4, "Les pêcheurs, encore les pêcheurs", title="Pêcheurs"),
        _page(1, "delta", 6, "Un marché <b>gras</b> & \ue000 bruyant"),
        _page(1, "delta", 7, f"{CANARY} marché retiré"),
    ),
    category="histoire",
    doc_type="journal",
)
CHANTS = _content(
    2,
    ORG_T,
    "chants",
    "Chants",
    (_page(2, "chants", 1, "Le marché aux chants", page_date_start=date(1970, 6, 1)),),
    category="musique",
    doc_type="photo",
)
SUSPENDED = _content(3, ORG_S, "suspendue", "S", (_page(3, "suspendue", 1, f"{CANARY} marché"),))
EXPIRED = _content(
    4,
    ORG_S,
    "expiree",
    "E",
    (_page(4, "expiree", 1, f"{CANARY} marché"),),
    expires_at=NOW - timedelta(hours=1),
)
WITHDRAWN = _content(5, ORG_S, "retiree", "R", (_page(5, "retiree", 1, f"{CANARY} marché"),))
EXPIRING = _content(
    6,
    ORG_T,
    "bientot",
    "B",
    (_page(6, "bientot", 1, "Les pirogues du soir"),),
    expires_at=NOW + timedelta(days=1),
)


def _engine(pg: Any, role: str) -> Any:
    return db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
        pool_size=2,
    )


async def _truncate(pg: Any) -> None:
    conn = await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute(
            "TRUNCATE pub.search_entry, pub.block, pub.page, pub.oai_record,"
            " pub.publication, pub.organization CASCADE"
        )
    finally:
        await conn.close()


@pytest.fixture
async def world(kimoko_postgres_at_head: Any) -> AsyncIterator[Any]:
    pg = kimoko_postgres_at_head
    await _truncate(pg)
    writer = _engine(pg, "publisher_writer")
    try:
        async with db.session_factory(writer).begin() as session:
            for content in (DELTA, CHANTS, SUSPENDED, EXPIRED, WITHDRAWN, EXPIRING):
                await write_publication(session, content, at=NOW)
            await withdraw_publication(session, _pub_id(5), at=NOW)
        conn = await asyncpg.connect(pg.dsn("publisher_writer", "kimoko_public"))
        try:
            # A suspension only turns the publication off: its search entries stay.
            await conn.execute(
                "UPDATE pub.publication SET is_active = false WHERE id = $1", _pub_id(3)
            )
            await conn.execute(  # H-02: a withdrawn page keeps its search entry here
                "UPDATE pub.page SET is_withdrawn_notice = true,"
                " withdrawn_notice = 'Page retirée' WHERE id = $1",
                _page_id(1, 7),
            )
            kept = await conn.fetchval(
                "SELECT count(*) FROM pub.search_entry WHERE public_text LIKE $1", f"%{CANARY}%"
            )
        finally:
            await conn.close()
        assert kept == 3  # suspended, expired, withdrawn notice: the canary is in the index
    finally:
        await writer.dispose()
    try:
        yield pg
    finally:
        await _truncate(pg)


@pytest.fixture
def frozen() -> Iterator[FrozenClock]:
    with use_clock(FrozenClock(NOW)) as clock:
        yield clock


@pytest.fixture
async def client(world: Any, frozen: FrozenClock) -> AsyncIterator[httpx.AsyncClient]:
    engine = _engine(world, "public_reader")
    app = main_public_api.build_app(engine, cursors=CursorCodec([KEY]), portal_url=PORTAL)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


def _problem(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == code


def _ids(items: list[dict[str, Any]]) -> list[str]:
    return [
        f"{i['publication']['org']['slug']}/{i['publication']['slug']}/{i['number']}" for i in items
    ]


async def _search(client: httpx.AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(SEARCH, params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _walk(client: httpx.AsyncClient, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor = None
    for _ in range(20):
        body = await _search(client, **params, **({"cursor": cursor} if cursor else {}))
        items += body["items"]
        cursor = body["next_cursor"]
        if cursor is None:
            return items
    raise AssertionError("the cursor never ends")


# --- results -------------------------------------------------------------------------------


async def test_the_search_finds_published_pages_across_organisations(client):
    body = await _search(client, q="marché")
    assert sorted(_ids(body["items"])) == ["fonds-s/delta/1", "fonds-s/delta/6", "fonds-t/chants/1"]
    assert body["total_estimate"] == 3
    assert body["next_cursor"] is None
    first = next(
        i for i in body["items"] if i["number"] == 1 and i["publication"]["slug"] == "delta"
    )
    assert first == {
        "publication": {
            "org": {"slug": "fonds-s", "name": "S"},
            "slug": "delta",
            "title": "Archives du delta",
        },
        "number": 1,
        "title": "Le marché",
        "date": {"start": "1958-03-01", "end": None, "precision": "day"},
        "snippet": first["snippet"],
        "citation": {
            "text": "delta, page 1, archivée le 23/11/2026",
            "public_identifier": "x/delta/p/1",
        },
        "permalink": f"{PORTAL}/p/fonds-s/delta/1",
        "page": f"{PREFIX}/publications/fonds-s/delta/pages/1",
    }
    assert "<mark>marché</mark>" in first["snippet"]


async def test_the_search_ignores_accents_and_word_forms(client):
    assert sorted(_ids((await _search(client, q="MARCHE"))["items"])) == sorted(
        _ids((await _search(client, q="marché"))["items"])
    )
    pirogues = _ids((await _search(client, q="pirogue"))["items"])
    assert sorted(pirogues) == ["fonds-s/delta/2", "fonds-t/bientot/1"]


async def test_a_title_alone_finds_nothing_but_lifts_a_page(client):
    # "delta" is only in the publication's title, which page 2 (untitled) carries.
    body = await _search(client, q="delta")
    assert body == {"items": [], "next_cursor": None, "total_estimate": 0}
    ranked = _ids((await _search(client, q="pêcheurs"))["items"])
    assert ranked == ["fonds-s/delta/4", "fonds-s/delta/1"]


async def test_the_snippet_holds_no_tag_but_mark(client):
    body = await _search(client, q="bruyant")
    (item,) = body["items"]
    snippet = item["snippet"]
    # ts_headline drops the markup of the text; what is left is escaped.
    assert re.findall(r"</?([a-z]+)", snippet) == ["mark", "mark"]
    assert "gras" in snippet
    assert "&amp;" in snippet
    assert "\ue000" not in snippet
    assert snippet.count("<mark>") == snippet.count("</mark>") == 1
    assert "<mark>bruyant</mark>" in snippet


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"org": "fonds-t"}, ["fonds-t/chants/1"]),
        ({"org": "fonds-x"}, []),
        ({"type": "journal"}, ["fonds-s/delta/1", "fonds-s/delta/6"]),
        ({"category": "musique"}, ["fonds-t/chants/1"]),
        ({"from": "1960-01-01"}, ["fonds-t/chants/1"]),  # an undated page is left out
        ({"to": "1960-01-01"}, ["fonds-s/delta/1"]),
        ({"from": "1958-03-01", "to": "1958-03-01"}, ["fonds-s/delta/1"]),
    ],
)
async def test_the_filters_apply_before_ranking_and_counting(client, params, expected):
    body = await _search(client, q="marché", **params)
    assert sorted(_ids(body["items"])) == expected
    assert body["total_estimate"] == len(expected)


async def test_the_cursor_walks_every_result_once_in_rank_order(client):
    whole = (await _search(client, q="marché"))["items"]
    walked = await _walk(client, q="marché", limit=1)
    assert _ids(walked) == _ids(whole)
    page = await _search(client, q="marché", limit=1)
    assert page["total_estimate"] == 3  # the estimate is the whole filtered set, on every page
    assert UUID_RE.search(page["next_cursor"]) is None


async def test_the_estimate_is_capped(client, monkeypatch):
    monkeypatch.setattr(search_repository, "ESTIMATE_CAP", 2)
    body = await _search(client, q="marché")
    assert body["total_estimate"] == 2
    assert len(body["items"]) == 3


async def test_a_cursor_from_another_query_or_tampered_is_refused(client):
    cursor = (await _search(client, q="marché", limit=1))["next_cursor"]
    _problem(
        await client.get(SEARCH, params={"q": "pêcheurs", "cursor": cursor}), 400, "INVALID_CURSOR"
    )
    _problem(
        await client.get(SEARCH, params={"q": "marché", "org": "fonds-s", "cursor": cursor}),
        400,
        "INVALID_CURSOR",
    )
    _problem(
        await client.get(SEARCH, params={"q": "marché", "cursor": cursor[:-3] + "xyz"}),
        400,
        "INVALID_CURSOR",
    )


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"q": ""},
        {"q": "   "},
        {"q": "a" * 201},
        {"q": "marché", "limit": 0},
        {"q": "marché", "limit": 101},
        {"q": "marché", "from": "1970-01-01", "to": "1960-01-01"},
        {"q": "marché", "from": "hier"},
        {"q": "marché", "org": "Fonds S"},
    ],
)
async def test_invalid_parameters_are_refused(client, params):
    _problem(await client.get(SEARCH, params=params), 422, "VALIDATION_ERROR")


# --- canary (INV-9) ------------------------------------------------------------------------


async def test_the_canary_never_comes_out(client):
    body = await _search(client, q=CANARY)
    assert body == {"items": [], "next_cursor": None, "total_estimate": 0}
    for q in ("marché", "retiré", CANARY.lower()):
        response = await client.get(SEARCH, params={"q": q})
        assert response.status_code == 200
        assert CANARY not in response.text
        assert CANARY.lower() not in response.text.lower()
        assert UUID_RE.search(response.text) is None
    assert (await _search(client, q="retiré"))["total_estimate"] == 0


async def test_the_expiry_is_read_at_the_time_of_the_request(client, frozen):
    assert "fonds-t/bientot/1" in _ids((await _search(client, q="soir"))["items"])
    frozen.advance(timedelta(days=2))
    assert (await _search(client, q="soir"))["total_estimate"] == 0


# --- headers and rate limit ----------------------------------------------------------------


async def test_results_are_cacheable_and_keyed_by_publication(client):
    response = await client.get(SEARCH, params={"q": "marché"})
    assert response.headers["Cache-Control"] == "public, s-maxage=300"
    assert set(response.headers["Surrogate-Key"].split()) == {
        f"pub-{_pub_id(1)}",
        f"pub-{_pub_id(2)}",
    }
    again = await client.get(
        SEARCH, params={"q": "marché"}, headers={"If-None-Match": response.headers["ETag"]}
    )
    assert again.status_code == 304


async def test_the_search_has_its_own_rate_limit(world, frozen):
    limits = RateLimits(
        public_search="2/minute/ip",
        public_get="100/minute/ip",
        public_reports="5/hour/ip",
        oai="30/minute/ip",
        private_per_user="600/minute",
        archive_preview="30/minute",
    )
    engine = _engine(world, "public_reader")
    app = main_public_api.build_app(
        engine, cursors=CursorCodec([KEY]), rate_limits=limits, portal_url=PORTAL
    )
    transport = httpx.ASGITransport(app=app, client=("198.51.100.7", 4000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        statuses = [(await http.get(SEARCH, params={"q": "marché"})).status_code for _ in range(3)]
        other = await http.get(f"{PREFIX}/organizations")
    await engine.dispose()
    assert statuses == [200, 200, 429]
    assert other.status_code == 200
