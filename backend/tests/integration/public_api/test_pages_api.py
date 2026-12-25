"""Public pages (E11.4b; API_SPECIFICATION.md §10.1, §10.2; ADR 0075), read as `public_reader`
from a real `kimoko_public` and a real bucket `public`.

`pub` is written as `publisher_writer` with the publisher's own writes; the objects are put in a
MinIO bucket. Pages 3, 5, 9 and 11 are published (11 as a withdrawn notice, H-02): the numbers in
between never appear. An ended publication never leaks (canary, INV-9).
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr

from kimoko import main_public_api
from kimoko.core import db
from kimoko.core.clock import FrozenClock, use_clock
from kimoko.core.pagination import CursorCodec
from kimoko.modules.publication.publisher.repositories.public_zone import (
    withdraw_publication,
    write_publication,
)
from kimoko.modules.publication.publisher.rows import (
    PubBlock,
    PublicationContent,
    PubOaiRecord,
    PubOrganization,
    PubPage,
    PubPublication,
)
from kimoko.public_api.bucket import PublicReaderBucket
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
ARCHIVED = datetime(2026, 11, 23, 10, 14, 3, tzinfo=UTC)
CANARY = "CANARYPAGES5521XK"
KEY = b"p" * 32
PREFIX = "/public/v1"
PORTAL = "https://portail.example"
BUCKET = "t-public-pages"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

ORG = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000c001"), slug="fonds-p", name="P")
PUB_MAIN = UUID("0193a1b2-0000-7000-8000-00000000d001")
PUB_VIEW = UUID("0193a1b2-0000-7000-8000-00000000d002")
PUB_ENDED = UUID("0193a1b2-0000-7000-8000-00000000d003")

THUMB_KEY = f"{ORG.id}/{PUB_MAIN}/p3/thumbnail/a.webp"
COPY_KEY = f"{ORG.id}/{PUB_MAIN}/p3/public_copy/b.pdf"
POSITIONS_KEY = f"{ORG.id}/{PUB_MAIN}/p3/word_positions/c.json"
MEDIA_KEY = f"{ORG.id}/{PUB_MAIN}/p5/light_copy/d.webp"
VIEW_COPY_KEY = f"{ORG.id}/{PUB_VIEW}/p1/public_copy/e.pdf"
OBJECTS = {
    THUMB_KEY: b"RIFF-thumbnail",
    COPY_KEY: b"%PDF-1.7 public copy",
    POSITIONS_KEY: json.dumps({"version": 1, "blocks": []}).encode(),
    MEDIA_KEY: b"RIFF-light",
    VIEW_COPY_KEY: b"%PDF-1.7 view only",
}
SHA = "a" * 64


def _page_id(publication: UUID, number: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-{int(str(publication)[-3:]):04d}{number:08d}")


def _block(position: int, kind: str, **extra: Any) -> PubBlock:
    return PubBlock(
        position=position,
        type=kind,
        status="documented_fact",
        origin="human",
        validation_level="validated",
        is_unsourced=extra.pop("is_unsourced", False),
        **extra,
    )


def _page(publication: UUID, number: int, **extra: Any) -> PubPage:
    return PubPage(
        id=_page_id(publication, number),
        number=number,
        archived_at=ARCHIVED,
        citation=f"Mémoire, page {number}, archivée le 23/11/2026",
        public_identifier=f"fonds-p/memoire/p/{number}",
        is_partial=extra.pop("is_partial", False),
        public_text=extra.pop("public_text", f"texte {number}"),
        public_sha256=SHA,
        **extra,
    )


MAIN = PublicationContent(
    organization=ORG,
    publication=PubPublication(
        id=PUB_MAIN,
        organization_id=ORG.id,
        slug="memoire",
        title="Mémoire du village",
        published_at=NOW,
        download_terms="download_allowed",
        public_page_count=4,
        language="fr",
    ),
    pages=(
        _page(
            PUB_MAIN,
            3,
            title="Le marché",
            page_date_start=date(1960, 1, 1),
            page_date_end=date(1960, 12, 31),
            date_precision="year",
            thumbnail_key=THUMB_KEY,
            public_copy_key=COPY_KEY,
            word_positions_key=POSITIONS_KEY,
            blocks=(_block(1, "text", text_html="<p>Le marché</p>"),),
        ),
        _page(
            PUB_MAIN,
            5,
            title="Photographies",
            is_partial=True,
            errata_page_number=9,
            blocks=(
                _block(2, "image", media_key=MEDIA_KEY, caption="Place", is_unsourced=True),
                _block(
                    1,
                    "text",
                    text_html="<p>Légende</p>",
                    validated_by_name="Ada",
                    validated_at=ARCHIVED,
                    sources=({"type": "oral_source", "reference": "Entretien"},),
                ),
            ),
        ),
        _page(
            PUB_MAIN,
            9,
            title="Erratum",
            page_date_start=date(1950, 5, 1),
            date_precision="month",
            corrects_page_number=5,
            blocks=(_block(1, "text", text_html="<p>Correction</p>"),),
        ),
        _page(PUB_MAIN, 11, title="Retirée"),
    ),
    oai_record=PubOaiRecord(
        identifier="oai:kimoko.test:fonds-p/memoire", set_spec="fonds-p", metadata_dc={}
    ),
)
VIEW_ONLY = PublicationContent(
    organization=ORG,
    publication=PubPublication(
        id=PUB_VIEW,
        organization_id=ORG.id,
        slug="consultation",
        title="Consultation seule",
        published_at=NOW,
        download_terms="view_only",
        public_page_count=1,
    ),
    pages=(_page(PUB_VIEW, 1, public_copy_key=VIEW_COPY_KEY),),
    oai_record=PubOaiRecord(
        identifier="oai:kimoko.test:fonds-p/consultation", set_spec="fonds-p", metadata_dc={}
    ),
)
ENDED = PublicationContent(
    organization=ORG,
    publication=PubPublication(
        id=PUB_ENDED,
        organization_id=ORG.id,
        slug="fin",
        title=f"Retirée {CANARY}",
        published_at=NOW,
        download_terms="download_allowed",
        public_page_count=1,
    ),
    pages=(_page(PUB_ENDED, 1, title=CANARY, public_text=CANARY),),
    oai_record=PubOaiRecord(
        identifier="oai:kimoko.test:fonds-p/fin", set_spec="fonds-p", metadata_dc={}
    ),
)


def _engine(pg: KimokoPostgres, role: str) -> Any:
    return db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
        pool_size=2,
    )


async def _truncate(pg: KimokoPostgres) -> None:
    conn = await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute(
            "TRUNCATE pub.search_entry, pub.block, pub.page, pub.oai_record,"
            " pub.publication, pub.organization CASCADE"
        )
    finally:
        await conn.close()


@pytest.fixture(scope="module")
def bucket(kimoko_minio: KimokoMinio) -> PublicReaderBucket:
    client = kimoko_minio.client()
    existing = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    if BUCKET not in existing:
        client.create_bucket(Bucket=BUCKET)
    for key, data in OBJECTS.items():
        client.put_object(Bucket=BUCKET, Key=key, Body=data)
    return PublicReaderBucket(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        bucket=BUCKET,
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


@pytest.fixture
async def world(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[KimokoPostgres]:
    pg = kimoko_postgres_at_head
    await _truncate(pg)
    writer = _engine(pg, "publisher_writer")
    try:
        async with db.session_factory(writer).begin() as session:
            for content in (MAIN, VIEW_ONLY, ENDED):
                await write_publication(session, content, at=NOW)
            await withdraw_publication(session, PUB_ENDED, at=NOW)
        conn = await asyncpg.connect(pg.dsn("publisher_writer", "kimoko_public"))
        try:  # H-02: the notice only, no copy (`ck_pub_page_notice`)
            await conn.execute(
                "UPDATE pub.page SET is_withdrawn_notice = true,"
                " withdrawn_notice = 'Page retirée pour un motif légal',"
                " public_copy_key = NULL, light_copy_key = NULL WHERE id = $1",
                _page_id(PUB_MAIN, 11),
            )
        finally:
            await conn.close()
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
async def client(
    world: KimokoPostgres, frozen: FrozenClock, bucket: PublicReaderBucket
) -> AsyncIterator[httpx.AsyncClient]:
    engine = _engine(world, "public_reader")
    app = main_public_api.build_app(
        engine, cursors=CursorCodec([KEY]), bucket=bucket, portal_url=PORTAL
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


def _problem(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == code


PAGES = f"{PREFIX}/publications/fonds-p/memoire/pages"


async def _walk(client: httpx.AsyncClient, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor = None
    for _ in range(20):
        query = {**params, **({"cursor": cursor} if cursor else {})}
        response = await client.get(PAGES, params=query)
        assert response.status_code == 200, response.text
        body = response.json()
        items += body["items"]
        cursor = body["next_cursor"]
        if cursor is None:
            return items
    raise AssertionError("pagination never ends")


# --- list ----------------------------------------------------------------------------------


async def test_pages_are_listed_by_number_and_by_chronology(client):
    by_number = await _walk(client)
    assert [p["number"] for p in by_number] == [3, 5, 9, 11]
    assert [p["number"] for p in await _walk(client, limit=1)] == [3, 5, 9, 11]
    # Chronology: dated pages first, the undated ones after, by number.
    assert [p["number"] for p in await _walk(client, order="chronology")] == [9, 3, 5, 11]
    assert [p["number"] for p in await _walk(client, order="chronology", limit=1)] == [9, 3, 5, 11]
    first = by_number[0]
    assert first["thumbnail"] == f"{PAGES}/3/files/thumbnail"
    assert first["date"] == {"start": "1960-01-01", "end": "1960-12-31", "precision": "year"}
    assert by_number[1]["thumbnail"] is None
    assert by_number[1]["is_partial"] is True
    assert by_number[3]["withdrawn"] is True


async def test_a_tampered_or_foreign_page_cursor_is_refused(client):
    cursor = (await client.get(PAGES, params={"limit": 1})).json()["next_cursor"]
    tampered = cursor[:-2] + ("AA" if not cursor.endswith("AA") else "BB")
    _problem(await client.get(PAGES, params={"cursor": tampered}), 400, "INVALID_CURSOR")
    foreign = {"cursor": cursor, "order": "chronology"}
    _problem(await client.get(PAGES, params=foreign), 400, "INVALID_CURSOR")


# --- page ----------------------------------------------------------------------------------


async def test_a_public_page_shows_its_blocks_trust_and_navigation(client):
    response = await client.get(f"{PAGES}/5")
    assert response.status_code == 200
    page = response.json()
    assert page["publication"] == {
        "org": {"slug": "fonds-p", "name": "P"},
        "slug": "memoire",
        "title": "Mémoire du village",
    }
    assert page["citation"] == {
        "text": "Mémoire, page 5, archivée le 23/11/2026",
        "public_identifier": "fonds-p/memoire/p/5",
    }
    assert page["permalink"] == f"{PORTAL}/p/fonds-p/memoire/5"
    assert page["navigation"] == {"previous_number": 3, "next_number": 9}
    assert page["erratum"] == {"number": 9, "permalink": f"{PORTAL}/p/fonds-p/memoire/9"}
    assert page["corrects"] is None
    assert page["download_allowed"] is True
    assert page["is_partial"] is True
    assert [b["position"] for b in page["blocks"]] == [1, 2]
    text, image = page["blocks"]
    assert text["html"] == "<p>Légende</p>"
    assert text["media"] is None
    assert text["trust"]["validated_by"] == "Ada"
    assert text["sources"] == [{"type": "oral_source", "reference": "Entretien"}]
    assert image["media"] == {"light": f"{PAGES}/5/blocks/2/media", "thumbnail": None}
    assert all("unsourced" in block for block in page["blocks"])  # INV-8
    assert image["unsourced"] is True
    assert text["unsourced"] is False
    assert "label" not in page["date"]
    assert response.headers["Surrogate-Key"] == f"pub-{PUB_MAIN}"
    assert response.headers["Cache-Control"] == "public, s-maxage=300"


async def test_the_erratum_points_back_and_the_navigation_ends(client):
    page = (await client.get(f"{PAGES}/9")).json()
    assert page["corrects"] == {"number": 5, "permalink": f"{PORTAL}/p/fonds-p/memoire/5"}
    first = (await client.get(f"{PAGES}/3")).json()
    assert first["navigation"] == {"previous_number": None, "next_number": 5}


async def test_a_withdrawn_page_shows_its_notice_without_blocks(client):
    response = await client.get(f"{PAGES}/11")
    assert response.status_code == 200
    page = response.json()
    assert page["withdrawn_notice"] == "Page retirée pour un motif légal"
    assert page["blocks"] == []
    assert page["navigation"] == {"previous_number": 9, "next_number": None}


async def test_unknown_pages_and_ended_publications_answer_404(client):
    for path in (
        f"{PAGES}/4",
        f"{PAGES}/12",
        f"{PREFIX}/publications/fonds-p/fin/pages/1",
        f"{PREFIX}/publications/fonds-p/fin/pages",
        f"{PREFIX}/publications/autre/memoire/pages/3",
        f"{PREFIX}/cite/fonds-p/fin/1",
    ):
        _problem(await client.get(path), 404, "NOT_FOUND")
    _problem(await client.get(f"{PAGES}/0"), 422, "VALIDATION_ERROR")


# --- files ---------------------------------------------------------------------------------


async def test_a_file_redirects_to_a_short_presigned_url_never_cached(client):
    response = await client.get(f"{PAGES}/3/files/thumbnail")
    assert response.status_code == 302
    assert response.headers["Cache-Control"] == "no-store"
    location = response.headers["Location"]
    assert "X-Amz-Expires=300" in location
    async with httpx.AsyncClient() as outside:
        fetched = await outside.get(location)
    assert fetched.status_code == 200
    assert fetched.content == OBJECTS[THUMB_KEY]
    copy = await client.get(f"{PAGES}/3/files/public_copy")
    assert copy.status_code == 302


async def test_the_public_copy_needs_the_download_terms(client):
    path = f"{PREFIX}/publications/fonds-p/consultation/pages/1/files/public_copy"
    _problem(await client.get(path), 404, "NOT_FOUND")


async def test_a_missing_or_unknown_file_kind_is_refused(client):
    _problem(await client.get(f"{PAGES}/3/files/light_copy"), 404, "NOT_FOUND")
    _problem(await client.get(f"{PAGES}/11/files/public_copy"), 404, "NOT_FOUND")
    _problem(await client.get(f"{PAGES}/3/files/word_positions"), 422, "VALIDATION_ERROR")


async def test_the_media_of_a_block_redirects_to_its_file(client):
    response = await client.get(f"{PAGES}/5/blocks/2/media")
    assert response.status_code == 302
    assert response.headers["Cache-Control"] == "no-store"
    async with httpx.AsyncClient() as outside:
        assert (await outside.get(response.headers["Location"])).content == OBJECTS[MEDIA_KEY]
    _problem(await client.get(f"{PAGES}/5/blocks/1/media"), 404, "NOT_FOUND")
    _problem(await client.get(f"{PAGES}/5/blocks/7/media"), 404, "NOT_FOUND")


# --- positions -----------------------------------------------------------------------------


async def test_the_positions_are_returned_with_cache_headers(client):
    response = await client.get(f"{PAGES}/3/positions")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.content == OBJECTS[POSITIONS_KEY]
    etag = response.headers["ETag"]
    again = await client.get(f"{PAGES}/3/positions", headers={"If-None-Match": etag})
    assert again.status_code == 304
    _problem(await client.get(f"{PAGES}/5/positions"), 404, "NOT_FOUND")


# --- citation ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fmt", "media_type"),
    [
        ("text", "text/plain"),
        ("ris", "application/x-research-info-systems"),
        ("bibtex", "application/x-bibtex"),
        ("csl-json", "application/vnd.citationstyles.csl+json"),
    ],
)
async def test_a_page_is_cited_in_four_formats(client, fmt, media_type):
    response = await client.get(f"{PREFIX}/cite/fonds-p/memoire/3", params={"format": fmt})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media_type)
    assert "fonds-p/memoire" in response.text
    assert f"{PORTAL}/p/fonds-p/memoire/3" in response.text
    if fmt == "ris":
        assert response.text.startswith("TY  - GEN\r\n")
    if fmt == "csl-json":
        (item,) = json.loads(response.text)
        assert item["issued"] == {"date-parts": [[1960]]}


async def test_an_unknown_citation_format_is_refused(client):
    response = await client.get(f"{PREFIX}/cite/fonds-p/memoire/3", params={"format": "autre"})
    _problem(response, 422, "VALIDATION_ERROR")


# --- nothing internal, nothing ended -------------------------------------------------------


async def test_no_internal_identifier_and_no_ended_content_leak(client):
    bodies = [
        (await client.get(PAGES)).text,
        (await client.get(PAGES, params={"order": "chronology"})).text,
        *[(await client.get(f"{PAGES}/{n}")).text for n in (3, 5, 9, 11)],
        *[
            (await client.get(f"{PREFIX}/cite/fonds-p/memoire/3", params={"format": f})).text
            for f in ("text", "ris", "bibtex", "csl-json")
        ],
        (await client.get(f"{PREFIX}/publications/fonds-p/fin/pages/1")).text,
    ]
    for body in bodies:
        assert not UUID_RE.search(body), body
        assert CANARY not in body
