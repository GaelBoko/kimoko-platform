"""OAI-PMH at `/oai` (E11.5; API_SPECIFICATION.md §11; ADR 0077), read as `public_reader` from a
real `kimoko_public` written with the publisher's own writes.

Five publications: `journal` and `carnet` live, `suspendue` (inactive), `expiree` (expiry passed)
and `retiree` (withdrawn, its record marked deleted). The three ended ones are deleted records,
without metadata; the canary in their Dublin Core never comes out (INV-9, API-17).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from xml.etree import ElementTree as ET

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
from kimoko.public_api.oai_protocol import Repository
from kimoko.public_api.routers import oai as oai_router

pytestmark = pytest.mark.docker

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
CANARY = "CANARYOAI4417MV"
KEY = b"o" * 32
BASE = "https://portail.example/oai"
NS = {
    "o": "http://www.openarchives.org/OAI/2.0/",
    "oai_dc": "http://www.openarchives.org/OAI/2.0/oai_dc/",
    "dc": "http://purl.org/dc/elements/1.1/",
}
ORG_A = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000a0a1"), slug="fonds-a", name="A")
ORG_B = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000a0b1"), slug="fonds-b", name="B")
T_JOURNAL = datetime(2026, 12, 1, 8, 0, 0, 500000, tzinfo=UTC)
T_CARNET = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
T_SUSPENDED = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
T_EXPIRES = NOW - timedelta(hours=1)
T_WITHDRAWN = datetime(2026, 12, 22, 11, 0, tzinfo=UTC)
T_SOON = NOW + timedelta(days=1)


def _id(n: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-0000000b{n:04d}")


def _content(
    n: int, org: PubOrganization, slug: str, title: str, **extra: Any
) -> PublicationContent:
    return PublicationContent(
        organization=org,
        publication=PubPublication(
            id=_id(n),
            organization_id=org.id,
            slug=slug,
            title=title,
            published_at=NOW,
            download_terms="view_only",
            public_page_count=1,
            **extra,
        ),
        pages=(
            PubPage(
                id=_id(100 + n),
                number=1,
                archived_at=NOW,
                citation=f"{title}, page 1",
                public_identifier=f"{org.slug}/{slug}/p/1",
                is_partial=False,
                public_text=title,
                public_sha256="a" * 64,
            ),
        ),
        oai_record=PubOaiRecord(
            identifier=f"oai:portail.example:{org.slug}/{slug}",
            set_spec=org.slug,
            metadata_dc={
                "title": [title],
                "publisher": [org.name],
                "identifier": [f"{org.slug}/{slug}"],
            },
        ),
    )


JOURNAL = _content(1, ORG_A, "journal", "Journal de terrain")
CARNET = _content(2, ORG_B, "carnet", "Carnet")
SUSPENDED = _content(3, ORG_A, "suspendue", f"Suspendue {CANARY}")
EXPIRED = _content(4, ORG_A, "expiree", f"Expirée {CANARY}", expires_at=T_EXPIRES)
WITHDRAWN = _content(5, ORG_A, "retiree", f"Retirée {CANARY}")
SOON = _content(6, ORG_B, "bientot", "Bientôt", expires_at=T_SOON)
WRITES = (
    (JOURNAL, T_JOURNAL),
    (CARNET, T_CARNET),
    (SUSPENDED, T_CARNET),
    (EXPIRED, T_CARNET),
    (WITHDRAWN, T_CARNET),
    (SOON, T_CARNET),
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
            for content, at in WRITES:
                await write_publication(session, content, at=at)
            await withdraw_publication(session, _id(5), at=T_WITHDRAWN)
        conn = await asyncpg.connect(pg.dsn("publisher_writer", "kimoko_public"))
        try:  # a suspension turns the publication off; its record is untouched
            await conn.execute(
                "UPDATE pub.publication SET is_active = false, updated_at = $2 WHERE id = $1",
                _id(3),
                T_SUSPENDED,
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


def _app(engine: Any, **extra: Any) -> Any:
    return main_public_api.build_app(
        engine,
        cursors=CursorCodec([KEY]),
        oai_repository=Repository("Kimoko test", BASE, "oai@example.org"),
        **extra,
    )


@pytest.fixture
async def client(world: Any, frozen: FrozenClock) -> AsyncIterator[httpx.AsyncClient]:
    engine = _engine(world, "public_reader")
    transport = httpx.ASGITransport(app=_app(engine))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


async def _oai(client: httpx.AsyncClient, **params: str) -> ET.Element:
    response = await client.get("/oai", params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/xml; charset=utf-8"
    assert CANARY not in response.text
    return ET.fromstring(response.content)  # noqa: S314  # our own service's output


def _error(root: ET.Element) -> str | None:
    node = root.find("o:error", NS)
    return None if node is None else node.attrib["code"]


def _headers(root: ET.Element, verb: str) -> list[tuple[str, str, bool]]:
    path = f"o:{verb}/o:header" if verb == "ListIdentifiers" else f"o:{verb}/o:record/o:header"
    return [
        (
            h.findtext("o:identifier", namespaces=NS) or "",
            h.findtext("o:datestamp", namespaces=NS) or "",
            h.attrib.get("status") == "deleted",
        )
        for h in root.findall(path, NS)
    ]


def _oai_id(org: str, slug: str) -> str:
    return f"oai:portail.example:{org}/{slug}"


ALL = [
    (_oai_id("fonds-a", "expiree"), "2026-12-26T11:00:00Z", True),
    (_oai_id("fonds-a", "journal"), "2026-12-01T08:00:00Z", False),
    (_oai_id("fonds-a", "retiree"), "2026-12-22T11:00:00Z", True),
    (_oai_id("fonds-a", "suspendue"), "2026-12-20T10:00:00Z", True),
    (_oai_id("fonds-b", "bientot"), "2026-12-10T09:00:00Z", False),
    (_oai_id("fonds-b", "carnet"), "2026-12-10T09:00:00Z", False),
]


# --- verbs ---------------------------------------------------------------------------------


async def test_identify(client):
    root = await _oai(client, verb="Identify")
    assert root.find("o:request", NS).attrib == {"verb": "Identify"}
    node = root.find("o:Identify", NS)
    assert node.findtext("o:repositoryName", namespaces=NS) == "Kimoko test"
    assert node.findtext("o:baseURL", namespaces=NS) == BASE
    assert node.findtext("o:adminEmail", namespaces=NS) == "oai@example.org"
    assert node.findtext("o:earliestDatestamp", namespaces=NS) == "2026-12-01T08:00:00Z"
    assert node.findtext("o:deletedRecord", namespaces=NS) == "persistent"


async def test_list_metadata_formats(client):
    root = await _oai(client, verb="ListMetadataFormats")
    assert (
        root.findtext("o:ListMetadataFormats/o:metadataFormat/o:metadataPrefix", namespaces=NS)
        == "oai_dc"
    )
    known = await _oai(client, verb="ListMetadataFormats", identifier=_oai_id("fonds-a", "journal"))
    assert _error(known) is None
    unknown = await _oai(client, verb="ListMetadataFormats", identifier="oai:x:y")
    assert _error(unknown) == "idDoesNotExist"


async def test_list_sets(client):
    root = await _oai(client, verb="ListSets")
    sets = [
        (s.findtext("o:setSpec", namespaces=NS), s.findtext("o:setName", namespaces=NS))
        for s in root.findall("o:ListSets/o:set", NS)
    ]
    assert sets == [("fonds-a", "A"), ("fonds-b", "B")]


async def test_a_live_record_shows_its_dublin_core(client):
    root = await _oai(
        client, verb="GetRecord", identifier=_oai_id("fonds-a", "journal"), metadataPrefix="oai_dc"
    )
    record = root.find("o:GetRecord/o:record", NS)
    assert "status" not in record.find("o:header", NS).attrib
    dc = record.find("o:metadata/oai_dc:dc", NS)
    assert dc.findtext("dc:title", namespaces=NS) == "Journal de terrain"
    assert dc.findtext("dc:publisher", namespaces=NS) == "A"


@pytest.mark.parametrize(
    ("slug", "datestamp"),
    [
        ("suspendue", "2026-12-20T10:00:00Z"),  # the publication's last change
        ("expiree", "2026-12-26T11:00:00Z"),  # the expiry passed
        ("retiree", "2026-12-22T11:00:00Z"),  # the withdrawal written by the publisher
    ],
)
async def test_an_ended_publication_is_a_deleted_record(client, slug, datestamp):
    root = await _oai(
        client, verb="GetRecord", identifier=_oai_id("fonds-a", slug), metadataPrefix="oai_dc"
    )
    record = root.find("o:GetRecord/o:record", NS)
    header = record.find("o:header", NS)
    assert header.attrib == {"status": "deleted"}
    assert header.findtext("o:datestamp", namespaces=NS) == datestamp
    assert record.find("o:metadata", NS) is None


async def test_lists_hold_every_record_with_its_status(client):
    identifiers = await _oai(client, verb="ListIdentifiers", metadataPrefix="oai_dc")
    assert _headers(identifiers, "ListIdentifiers") == ALL
    records = await _oai(client, verb="ListRecords", metadataPrefix="oai_dc")
    assert _headers(records, "ListRecords") == ALL
    assert len(records.findall("o:ListRecords/o:record/o:metadata", NS)) == 3


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"set": "fonds-b"}, [ALL[4], ALL[5]]),
        ({"from": "2026-12-20"}, [ALL[0], ALL[2], ALL[3]]),
        ({"until": "2026-12-01"}, [ALL[1]]),
        ({"until": "2026-12-01T08:00:00Z"}, [ALL[1]]),  # 08:00:00.5 is in that second
        ({"from": "2026-12-01T08:00:01Z", "until": "2026-12-10T09:00:00Z"}, [ALL[4], ALL[5]]),
        ({"set": "fonds-a", "from": "2026-12-21", "until": "2026-12-22"}, [ALL[2]]),
    ],
)
async def test_selective_harvesting(client, params, expected):
    root = await _oai(client, verb="ListIdentifiers", metadataPrefix="oai_dc", **params)
    assert _headers(root, "ListIdentifiers") == expected


async def test_an_empty_selection_is_no_records_match(client):
    root = await _oai(client, verb="ListRecords", metadataPrefix="oai_dc", set="fonds-x")
    assert _error(root) == "noRecordsMatch"
    assert root.find("o:request", NS).attrib["set"] == "fonds-x"


async def test_the_expiry_is_read_at_the_time_of_the_request(client, frozen):
    identifier = _oai_id("fonds-b", "bientot")
    root = await _oai(client, verb="GetRecord", identifier=identifier, metadataPrefix="oai_dc")
    assert "status" not in root.find("o:GetRecord/o:record/o:header", NS).attrib
    frozen.advance(timedelta(days=2))
    root = await _oai(client, verb="GetRecord", identifier=identifier, metadataPrefix="oai_dc")
    header = root.find("o:GetRecord/o:record/o:header", NS)
    assert header.attrib == {"status": "deleted"}
    assert header.findtext("o:datestamp", namespaces=NS) == "2026-12-27T12:00:00Z"


# --- resumption ----------------------------------------------------------------------------


async def test_a_list_is_resumed_until_an_empty_token(client, monkeypatch):
    monkeypatch.setattr(oai_router, "PAGE_SIZE", 2)
    seen: list[tuple[str, str, bool]] = []
    root = await _oai(client, verb="ListRecords", metadataPrefix="oai_dc")
    pages = 1
    while True:
        seen += _headers(root, "ListRecords")
        token = root.find("o:ListRecords/o:resumptionToken", NS)
        if token is None or not token.text:
            break
        root = await _oai(client, verb="ListRecords", resumptionToken=token.text)
        assert root.find("o:request", NS).attrib == {
            "verb": "ListRecords",
            "resumptionToken": token.text,
        }
        pages += 1
    assert seen == ALL
    assert pages == 3
    assert token is not None  # the last page of a resumed list carries an empty token


async def test_a_resumed_list_keeps_its_selection(client, monkeypatch):
    monkeypatch.setattr(oai_router, "PAGE_SIZE", 1)
    root = await _oai(client, verb="ListIdentifiers", metadataPrefix="oai_dc", set="fonds-b")
    token = root.findtext("o:ListIdentifiers/o:resumptionToken", namespaces=NS)
    assert token
    nxt = await _oai(client, verb="ListIdentifiers", resumptionToken=token)
    assert _headers(nxt, "ListIdentifiers") == [ALL[5]]


async def test_a_bad_token_is_refused(client, monkeypatch):
    monkeypatch.setattr(oai_router, "PAGE_SIZE", 2)
    root = await _oai(client, verb="ListRecords", metadataPrefix="oai_dc")
    token = root.findtext("o:ListRecords/o:resumptionToken", namespaces=NS)
    assert token
    for verb, value in (
        ("ListIdentifiers", token),  # issued for another verb
        ("ListRecords", token[:-3] + "xyz"),
        ("ListRecords", "nonsense"),
        ("ListSets", "nonsense"),
    ):
        answer = await _oai(client, verb=verb, resumptionToken=value)
        assert _error(answer) == "badResumptionToken", verb


# --- protocol errors, POST, limits ---------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({}, "badVerb"),
        ({"verb": "Delete"}, "badVerb"),
        ({"verb": "GetRecord", "metadataPrefix": "oai_dc"}, "badArgument"),
        ({"verb": "ListRecords", "metadataPrefix": "marc21"}, "cannotDisseminateFormat"),
        (
            {"verb": "GetRecord", "identifier": "oai:x:y", "metadataPrefix": "oai_dc"},
            "idDoesNotExist",
        ),
    ],
)
async def test_protocol_errors_answer_200(client, params, code):
    root = await _oai(client, **params)
    assert _error(root) == code
    if code in {"badVerb", "badArgument"}:
        assert root.find("o:request", NS).attrib == {}


async def test_post_is_answered_as_get(client):
    response = await client.post(
        "/oai",
        content=b"verb=ListIdentifiers&metadataPrefix=oai_dc&set=fonds-b",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 200
    root = ET.fromstring(response.content)  # noqa: S314  # our own service's output
    assert _headers(root, "ListIdentifiers") == [ALL[4], ALL[5]]
    wrong = await client.post("/oai", content=b"{}", headers={"Content-Type": "application/json"})
    assert _error(ET.fromstring(wrong.content)) == "badVerb"  # noqa: S314


async def test_no_internal_identifier_comes_out(client):
    response = await client.get("/oai", params={"verb": "ListRecords", "metadataPrefix": "oai_dc"})
    for n in range(1, 7):
        assert str(_id(n)) not in response.text
    assert response.headers["Cache-Control"] == "public, s-maxage=300"


async def test_oai_has_its_own_rate_limit(world, frozen):
    limits = RateLimits(
        public_search="60/minute/ip",
        public_get="100/minute/ip",
        public_reports="5/hour/ip",
        oai="2/minute/ip",
        private_per_user="600/minute",
        archive_preview="30/minute",
    )
    engine = _engine(world, "public_reader")
    transport = httpx.ASGITransport(
        app=_app(engine, rate_limits=limits), client=("198.51.100.9", 4000)
    )
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        get = (await http.get("/oai", params={"verb": "Identify"})).status_code
        post = (
            await http.post(
                "/oai",
                content=b"verb=Identify",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        ).status_code
        third = await http.get("/oai", params={"verb": "Identify"})
        other = await http.get("/public/v1/organizations")
    await engine.dispose()
    assert (get, post) == (200, 200)
    assert third.status_code == 429
    assert third.json()["code"] == "RATE_LIMITED"
    assert other.status_code == 200
