"""Reporting a published content (E12.2a, ADR 0086; API_SPECIFICATION.md §10.3, ARCH-07, API-18).

The real `main_public_api.build_app` on a real `kimoko_public`, as `public_reader`. A report is
written only on what the portal shows; the answer is the same `202` whatever the publication or
the page (INV-9); a token is spent once, between 3 seconds and 30 minutes; 5 reports an hour per
address; the portal's origin only.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr

from kimoko import main_public_api
from kimoko.core import db, ids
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
from kimoko.public_api.report_challenge import ReportChallenges
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
KEY = b"r" * 32
PORTAL = "https://portail.test"
PATH = "/public/v1/reports"
ORG = PubOrganization(id=ids.new_id(), slug="fonds-r", name="Fonds R")
LIVE = ids.new_id()
GONE = ids.new_id()
LIMITS = RateLimits(
    public_search="1000/minute/ip",
    public_get="1000/minute/ip",
    public_reports="5/hour/ip",
    oai="1000/minute/ip",
    private_per_user="1000/minute",
    archive_preview="1000/minute",
)


def _content(publication_id: UUID, slug: str) -> PublicationContent:
    return PublicationContent(
        organization=ORG,
        publication=PubPublication(
            id=publication_id,
            organization_id=ORG.id,
            slug=slug,
            title=f"Titre {slug}",
            published_at=NOW - timedelta(days=1),
            download_terms="view_only",
            public_page_count=1,
        ),
        pages=(
            PubPage(
                id=ids.new_id(),
                number=3,
                archived_at=NOW - timedelta(days=2),
                citation="citation",
                public_identifier=f"{ORG.slug}/{slug}/p/3",
                is_partial=False,
                public_text="texte",
            ),
        ),
        oai_record=PubOaiRecord(
            identifier=f"oai:kimoko.test:{ORG.slug}/{slug}",
            set_spec=ORG.slug,
            metadata_dc={"title": [slug]},
        ),
    )


def _engine(pg: KimokoPostgres, role: str) -> Any:
    return db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
        pool_size=2,
    )


async def _owner(pg: KimokoPostgres) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))


async def _truncate(pg: KimokoPostgres) -> None:
    conn = await _owner(pg)
    try:
        await conn.execute(
            "TRUNCATE pub.incoming_report, pub.search_entry, pub.block, pub.page,"
            " pub.oai_record, pub.publication, pub.organization CASCADE"
        )
    finally:
        await conn.close()


async def _reports(pg: KimokoPostgres) -> list[asyncpg.Record]:
    conn = await _owner(pg)
    try:
        return list(await conn.fetch("SELECT * FROM pub.incoming_report ORDER BY created_at"))
    finally:
        await conn.close()


@pytest.fixture
async def world(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[KimokoPostgres]:
    pg = kimoko_postgres_at_head
    await _truncate(pg)
    writer = _engine(pg, "publisher_writer")
    try:
        async with db.session_factory(writer).begin() as session:
            await write_publication(session, _content(LIVE, "vivant"), at=NOW)
            await write_publication(session, _content(GONE, "retire"), at=NOW)
            await withdraw_publication(session, GONE, at=NOW)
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
async def client(world: KimokoPostgres, frozen: FrozenClock) -> AsyncIterator[httpx.AsyncClient]:
    engine = _engine(world, "public_reader")
    app = main_public_api.build_app(
        engine,
        cursors=CursorCodec([KEY]),
        rate_limits=LIMITS,
        portal_url=PORTAL,
        report_challenges=ReportChallenges([KEY]),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


async def _token(client: httpx.AsyncClient, frozen: FrozenClock) -> str:
    response = await client.get(f"{PATH}/challenge")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    frozen.advance(timedelta(seconds=5))  # a person fills the form
    return str(response.json()["challenge_token"])


def _body(token: str, **overrides: Any) -> dict[str, Any]:
    return {
        "publication": "fonds-r/vivant",
        "page_number": 3,
        "reason": "personal_data",
        "message": "Mon nom apparaît page 3",
        "contact": "lecteur@example.org",
        "challenge_token": token,
        **overrides,
    }


async def _post(client: httpx.AsyncClient, body: dict[str, Any], **headers: str) -> httpx.Response:
    return await client.post(PATH, json=body, headers={"Origin": PORTAL, **headers})


async def test_a_report_on_a_published_page_is_written_once(
    client: httpx.AsyncClient, frozen: FrozenClock, world: KimokoPostgres
):
    response = await _post(client, _body(await _token(client, frozen)))
    assert response.status_code == 202
    assert response.json() == {"received": True}
    rows = await _reports(world)
    assert len(rows) == 1
    row = rows[0]
    assert (row["publication_id"], row["public_page_number"], row["reason"]) == (
        LIVE,
        3,
        "personal_data",
    )
    assert row["message"] == "Mon nom apparaît page 3"
    assert row["reporter_contact"] == "lecteur@example.org"


@pytest.mark.parametrize(
    "overrides",
    [
        {"publication": "fonds-r/inconnu"},  # unknown
        {"publication": "fonds-r/retire"},  # withdrawn
        {"publication": "autre/vivant"},  # another organisation's slug
        {"page_number": 4},  # not a page of the publication
    ],
)
async def test_the_answer_never_tells_what_is_not_published(
    client: httpx.AsyncClient,
    frozen: FrozenClock,
    world: KimokoPostgres,
    overrides: dict[str, Any],
):
    published = await _post(client, _body(await _token(client, frozen)))
    hidden = await _post(client, _body(await _token(client, frozen), **overrides))
    assert (hidden.status_code, hidden.json(), hidden.headers.get("cache-control")) == (
        published.status_code,
        published.json(),
        published.headers.get("cache-control"),
    )
    assert len(await _reports(world)) == 1  # INV-9: only the published one


async def test_a_report_without_page_and_blank_fields(
    client: httpx.AsyncClient, frozen: FrozenClock, world: KimokoPostgres
):
    body = _body(await _token(client, frozen), page_number=None, message="  ", contact="")
    assert (await _post(client, body)).status_code == 202
    row = (await _reports(world))[0]
    assert (row["public_page_number"], row["message"], row["reporter_contact"]) == (
        None,
        None,
        None,
    )


async def test_a_token_is_spent_once(client: httpx.AsyncClient, frozen: FrozenClock):
    token = await _token(client, frozen)
    assert (await _post(client, _body(token))).status_code == 202
    replay = await _post(client, _body(token))
    assert replay.status_code == 400
    assert replay.json()["code"] == "REPORT_CHALLENGE_INVALID"


async def test_a_token_too_young_too_old_or_forged_is_refused(
    client: httpx.AsyncClient, frozen: FrozenClock, world: KimokoPostgres
):
    young = (await client.get(f"{PATH}/challenge")).json()["challenge_token"]
    assert (await _post(client, _body(young))).status_code == 400  # a robot fills it at once
    old = (await client.get(f"{PATH}/challenge")).json()["challenge_token"]
    frozen.advance(timedelta(minutes=31))
    assert (await _post(client, _body(old))).status_code == 400
    forged = ReportChallenges([b"x" * 32]).issue()
    frozen.advance(timedelta(seconds=5))
    assert (await _post(client, _body(forged))).status_code == 400
    assert (await _post(client, _body("pas-un-jeton"))).status_code == 400
    assert await _reports(world) == []


async def test_only_the_portal_origin_may_report(
    client: httpx.AsyncClient, frozen: FrozenClock, world: KimokoPostgres
):
    token = await _token(client, frozen)
    other = await client.post(PATH, json=_body(token), headers={"Origin": "https://ailleurs.test"})
    assert other.status_code == 400
    missing = await client.post(PATH, json=_body(await _token(client, frozen)))
    assert missing.status_code == 400
    assert await _reports(world) == []


# Two tests: the rate limit (5 an hour, counted before the body is read) allows 5 posts each.
async def test_a_report_with_a_bad_field_is_refused(client: httpx.AsyncClient, frozen: FrozenClock):
    token = await _token(client, frozen)
    for body in (
        _body(token, reason="spam"),
        _body(token, publication="pas un slug"),
        _body(token, page_number=0),
    ):
        response = await _post(client, body)
        assert response.status_code == 422, body


async def test_a_report_too_long_or_with_an_extra_field_is_refused(
    client: httpx.AsyncClient, frozen: FrozenClock
):
    token = await _token(client, frozen)
    for body in (
        _body(token, message="x" * 4001),
        _body(token, contact="x" * 321),
        {**_body(token), "extra": 1},
    ):
        response = await _post(client, body)
        assert response.status_code == 422, body


async def test_cors_lets_only_the_portal_post_a_report(client: httpx.AsyncClient):
    """ADR 0086: the preflight of `POST /reports` passes for the portal's origin only."""

    def preflight(origin: str, method: str = "POST") -> dict[str, str]:
        return {
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "content-type",
        }

    portal = await client.options(PATH, headers=preflight(PORTAL))
    assert portal.status_code == 200
    assert portal.headers["access-control-allow-origin"] == PORTAL
    assert "POST" in portal.headers["access-control-allow-methods"]
    other = await client.options(PATH, headers=preflight("https://ailleurs.test"))
    assert other.status_code == 400
    assert "access-control-allow-origin" not in other.headers
    challenge = await client.options(
        f"{PATH}/challenge", headers=preflight("https://ailleurs.test", "GET")
    )
    assert challenge.status_code == 200  # the token itself is a public GET


async def test_five_reports_an_hour_per_address(client: httpx.AsyncClient, frozen: FrozenClock):
    statuses = [
        (await _post(client, _body(await _token(client, frozen)))).status_code for _ in range(6)
    ]
    assert statuses == [202, 202, 202, 202, 202, 429]


async def test_the_public_api_cannot_read_a_report_back(world: KimokoPostgres):
    """ARCH-07: what a visitor wrote never comes back through `public_reader`."""
    conn = await asyncpg.connect(world.dsn("public_reader", "kimoko_public"))
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.fetch("SELECT message FROM pub.incoming_report")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("DELETE FROM pub.page")
    finally:
        await conn.close()
