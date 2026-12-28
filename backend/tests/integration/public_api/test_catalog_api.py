"""The public catalogue (E11.4a; API_SPECIFICATION.md §10.1, §2): `/organizations` and
`/publications`, read as `public_reader` from a real `kimoko_public`.

`pub` is written as `publisher_writer` with the publisher's own writes; the application is the
real `main_public_api.build_app`. Only active, non-expired publications exist for the public
(API-17); nothing of an ended one leaks (canary, INV-9); no internal identifier is exposed.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr

from kimoko import main_public_api
from kimoko.core import db
from kimoko.core.clock import FrozenClock, use_clock
from kimoko.core.config import PublicApiSettings, RateLimits, load
from kimoko.core.pagination import CursorCodec
from kimoko.modules.publication.publisher.repositories.public_zone import (
    withdraw_publication,
    write_publication,
)
from kimoko.modules.publication.publisher.rows import (
    PublicationContent,
    PubOaiRecord,
    PubOrganization,
    PubPublication,
)
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
CANARY = "CANARYPUBLIC7741ZQ"
KEY = b"k" * 32
PREFIX = "/public/v1"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

ORG_A = PubOrganization(
    id=UUID("0193a1b2-0000-7000-8000-00000000a001"),
    slug="fonds-a",
    name="Fonds A",
    presentation={"about": "Archives du village"},
)
ORG_B = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000a002"), slug="fonds-b", name="B")
ORG_C = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000a003"), slug="fonds-c", name="C")
ORG_D = PubOrganization(id=UUID("0193a1b2-0000-7000-8000-00000000a004"), slug="fonds-d", name="D")


def _pid(n: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-00000000b{n:03d}")


@dataclass(frozen=True)
class Spec:
    org: PubOrganization
    n: int
    slug: str
    title: str
    published: datetime
    category: str | None = None
    doc_type: str | None = None
    start: date | None = None
    end: date | None = None
    description: str | None = None
    download: str = "view_only"
    expires: datetime | None = None
    withdrawn: bool = False


SPECS = (
    Spec(
        ORG_A,
        1,
        "journal",
        "Journal de Brazzaville",
        datetime(2026, 12, 1, tzinfo=UTC),
        "presse",
        "journal",
        date(1960, 1, 1),
        date(1960, 12, 31),
        description="Quotidien de l'indépendance",
    ),
    Spec(
        ORG_A,
        2,
        "lettres",
        "Lettres 100% inedites_x",
        datetime(2026, 12, 2, tzinfo=UTC),
        "correspondance",
        "lettre",
        date(1950, 3, 1),
        download="download_allowed",
    ),
    Spec(
        ORG_A,
        3,
        "registre",
        "Registre paroissial",
        datetime(2026, 12, 3, tzinfo=UTC),
        "presse",
        "registre",
        expires=NOW + timedelta(days=30),
    ),
    Spec(
        ORG_B,
        4,
        "journal",
        "Journal de Pointe-Noire",
        datetime(2026, 12, 4, tzinfo=UTC),
        "presse",
        "journal",
        date(1970, 5, 1),
        date(1971, 5, 1),
    ),
    # Ended: never visible, their canary never leaks.
    Spec(
        ORG_A,
        5,
        "secret",
        f"Retiré {CANARY}",
        datetime(2026, 12, 5, tzinfo=UTC),
        "presse",
        "journal",
        description=CANARY,
        withdrawn=True,
    ),
    Spec(
        ORG_A,
        6,
        "perime",
        f"Périmé {CANARY}",
        datetime(2026, 12, 6, tzinfo=UTC),
        "presse",
        "journal",
        description=CANARY,
        expires=NOW - timedelta(days=5),
    ),
    Spec(ORG_C, 7, "seul", f"Seul {CANARY}", datetime(2026, 12, 7, tzinfo=UTC), withdrawn=True),
    Spec(
        ORG_D,
        8,
        "vieux",
        f"Vieux {CANARY}",
        datetime(2026, 12, 8, tzinfo=UTC),
        expires=NOW - timedelta(days=1),
    ),
)
VISIBLE = {
    ("fonds-a", "journal"),
    ("fonds-a", "lettres"),
    ("fonds-a", "registre"),
    ("fonds-b", "journal"),
}


def _content(spec: Spec) -> PublicationContent:
    return PublicationContent(
        organization=spec.org,
        publication=PubPublication(
            id=_pid(spec.n),
            organization_id=spec.org.id,
            slug=spec.slug,
            title=spec.title,
            published_at=spec.published,
            download_terms=spec.download,
            public_page_count=0,
            description=spec.description,
            category=spec.category,
            doc_type=spec.doc_type,
            language="fr",
            document_date_start=spec.start,
            document_date_end=spec.end,
            date_precision="year" if spec.start else None,
            expires_at=spec.expires,
        ),
        pages=(),
        oai_record=PubOaiRecord(
            identifier=f"oai:kimoko.test:{spec.org.slug}/{spec.slug}/{spec.n}",
            set_spec=spec.org.slug,
            metadata_dc={"title": [spec.title]},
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


@pytest.fixture
async def world(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[KimokoPostgres]:
    pg = kimoko_postgres_at_head
    await _truncate(pg)
    writer = _engine(pg, "publisher_writer")
    try:
        async with db.session_factory(writer).begin() as session:
            for spec in SPECS:
                await write_publication(session, _content(spec), at=spec.published)
            for spec in SPECS:
                if spec.withdrawn:
                    await withdraw_publication(session, _pid(spec.n), at=NOW)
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
    app = main_public_api.build_app(engine, cursors=CursorCodec([KEY]))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


def _problem(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == code


async def _walk(client: httpx.AsyncClient, path: str, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor = None
    for _ in range(20):
        query = {**params, **({"cursor": cursor} if cursor else {})}
        response = await client.get(f"{PREFIX}{path}", params=query)
        assert response.status_code == 200, response.text
        body = response.json()
        items += body["items"]
        cursor = body["next_cursor"]
        if cursor is None:
            return items
    raise AssertionError("pagination never ends")


def _pairs(items: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(item["org"]["slug"], item["slug"]) for item in items]


# --- organisations -------------------------------------------------------------------------


async def test_only_organisations_with_an_active_publication_are_listed(client):
    response = await client.get(f"{PREFIX}/organizations")
    assert response.status_code == 200
    assert response.json() == {
        "items": [{"slug": "fonds-a", "name": "Fonds A"}, {"slug": "fonds-b", "name": "B"}],
        "next_cursor": None,
    }
    walked = await _walk(client, "/organizations", limit=1)
    assert [item["slug"] for item in walked] == ["fonds-a", "fonds-b"]


async def test_a_tampered_or_foreign_cursor_is_refused(client):
    first = (await client.get(f"{PREFIX}/organizations", params={"limit": 1})).json()
    cursor = first["next_cursor"]
    tampered = cursor[:-2] + ("AA" if not cursor.endswith("AA") else "BB")
    _problem(
        await client.get(f"{PREFIX}/organizations", params={"cursor": tampered}),
        400,
        "INVALID_CURSOR",
    )
    _problem(
        await client.get(f"{PREFIX}/publications", params={"cursor": cursor}),
        400,
        "INVALID_CURSOR",
    )
    page = (await client.get(f"{PREFIX}/publications", params={"limit": 1})).json()
    _problem(
        await client.get(
            f"{PREFIX}/publications", params={"cursor": page["next_cursor"], "sort": "title"}
        ),
        400,
        "INVALID_CURSOR",
    )


async def test_an_organisation_page_shows_its_presentation(client):
    response = await client.get(f"{PREFIX}/organizations/fonds-a")
    assert response.status_code == 200
    assert response.json() == {
        "slug": "fonds-a",
        "name": "Fonds A",
        "presentation": {"about": "Archives du village"},
    }


@pytest.mark.parametrize("slug", ["inconnu", "fonds-c", "fonds-d"])
async def test_an_unknown_or_ended_organisation_answers_404(client, slug):
    response = await client.get(f"{PREFIX}/organizations/{slug}")
    _problem(response, 404, "NOT_FOUND")
    unknown = (await client.get(f"{PREFIX}/organizations/inconnu")).json()
    assert set(response.json()) == set(unknown)
    assert CANARY not in response.text


# --- publications --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, VISIBLE),
        ({"org": "fonds-b"}, {("fonds-b", "journal")}),
        ({"type": "journal"}, {("fonds-a", "journal"), ("fonds-b", "journal")}),
        ({"category": "correspondance"}, {("fonds-a", "lettres")}),
        ({"from": "1965-01-01"}, {("fonds-b", "journal")}),
        ({"to": "1955-01-01"}, {("fonds-a", "lettres")}),
        ({"from": "1960-06-01", "to": "1960-07-01"}, {("fonds-a", "journal")}),
        ({"q": "JOURNAL"}, {("fonds-a", "journal"), ("fonds-b", "journal")}),
        ({"q": "indépendance"}, {("fonds-a", "journal")}),
        ({"q": "100%"}, {("fonds-a", "lettres")}),
        ({"q": "s_x"}, {("fonds-a", "lettres")}),
        ({"q": "%"}, {("fonds-a", "lettres")}),
        ({"q": "_"}, {("fonds-a", "lettres")}),
        ({"q": CANARY}, set()),
    ],
)
async def test_the_catalogue_filters(client, params, expected):
    assert set(_pairs(await _walk(client, "/publications", **params))) == expected


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (
            "recent",
            [
                ("fonds-b", "journal"),
                ("fonds-a", "registre"),
                ("fonds-a", "lettres"),
                ("fonds-a", "journal"),
            ],
        ),
        (
            "title",
            [
                ("fonds-a", "journal"),
                ("fonds-b", "journal"),
                ("fonds-a", "lettres"),
                ("fonds-a", "registre"),
            ],
        ),
        (
            "date",
            [
                ("fonds-a", "lettres"),
                ("fonds-a", "journal"),
                ("fonds-b", "journal"),
                ("fonds-a", "registre"),
            ],
        ),
    ],
)
@pytest.mark.parametrize("limit", [1, 3, 50])
async def test_each_sort_walks_every_publication_exactly_once(client, sort, order, limit):
    assert _pairs(await _walk(client, "/publications", sort=sort, limit=limit)) == order


@pytest.mark.parametrize(
    "params", [{"sort": "random"}, {"limit": 0}, {"limit": 201}, {"from": "hier"}, {"q": ""}]
)
async def test_invalid_parameters_are_refused(client, params):
    _problem(await client.get(f"{PREFIX}/publications", params=params), 422, "VALIDATION_ERROR")


async def test_a_publication_shows_its_terms(client):
    viewed = await client.get(f"{PREFIX}/publications/fonds-a/journal")
    allowed = await client.get(f"{PREFIX}/publications/fonds-a/lettres")
    assert viewed.status_code == allowed.status_code == 200
    body = viewed.json()
    assert body["org"] == {"slug": "fonds-a", "name": "Fonds A"}
    assert body["title"] == "Journal de Brazzaville"
    assert body["date"] == {"start": "1960-01-01", "end": "1960-12-31", "precision": "year"}
    assert (body["download_terms"], body["download_allowed"]) == ("view_only", False)
    assert body["public_page_count"] == 0
    assert body["expires_at"] is None
    assert (allowed.json()["download_terms"], allowed.json()["download_allowed"]) == (
        "download_allowed",
        True,
    )
    registre = (await client.get(f"{PREFIX}/publications/fonds-a/registre")).json()
    assert registre["expires_at"] is not None


@pytest.mark.parametrize(
    "path",
    [
        "fonds-a/secret",
        "fonds-a/perime",
        "fonds-c/seul",
        "fonds-d/vieux",
        "fonds-b/lettres",
        "fonds-x/journal",
    ],
)
async def test_an_ended_or_unknown_publication_answers_404(client, path):
    response = await client.get(f"{PREFIX}/publications/{path}")
    _problem(response, 404, "NOT_FOUND")
    assert CANARY not in response.text


async def test_the_expiry_is_read_at_the_time_of_the_request(client, frozen):
    assert (await client.get(f"{PREFIX}/publications/fonds-a/registre")).status_code == 200
    frozen.advance(timedelta(days=31))
    _problem(await client.get(f"{PREFIX}/publications/fonds-a/registre"), 404, "NOT_FOUND")


async def test_no_internal_identifier_nor_canary_is_exposed(client):
    paths = [
        "/organizations",
        "/organizations/fonds-a",
        "/publications",
        "/publications?sort=title",
        "/publications?sort=date",
        "/publications?q=journal",
        "/publications/fonds-a/journal",
        "/publications/fonds-b/journal",
    ]
    for path in paths:
        response = await client.get(f"{PREFIX}{path}")
        assert response.status_code == 200, path
        assert CANARY not in response.text, path
        assert UUID_RE.search(response.text) is None, path
    first = (await client.get(f"{PREFIX}/publications", params={"limit": 1})).json()
    assert UUID_RE.search(first["next_cursor"]) is None  # opaque cursor


# --- headers -------------------------------------------------------------------------------


async def test_public_responses_are_cacheable_and_keyed(client):
    detail = await client.get(
        f"{PREFIX}/publications/fonds-a/journal", headers={"Origin": "https://ailleurs.example"}
    )
    assert detail.headers["Cache-Control"] == "public, s-maxage=300"
    assert detail.headers["Surrogate-Key"] == f"pub-{_pid(1)}"
    assert detail.headers["Access-Control-Allow-Origin"] == "*"
    assert "set-cookie" not in detail.headers
    etag = detail.headers["ETag"]
    again = await client.get(
        f"{PREFIX}/publications/fonds-a/journal", headers={"If-None-Match": etag}
    )
    assert again.status_code == 304
    assert again.content == b""
    listing = await client.get(f"{PREFIX}/publications", params={"org": "fonds-a"})
    keys = set(listing.headers["Surrogate-Key"].split())
    assert keys == {f"pub-{_pid(n)}" for n in (1, 2, 3)}
    organizations = await client.get(f"{PREFIX}/organizations")
    assert organizations.headers["Cache-Control"] == "public, s-maxage=300"
    assert "set-cookie" not in organizations.headers


async def test_a_post_is_not_allowed_by_cors(client):
    preflight = await client.options(
        f"{PREFIX}/publications",
        headers={"Origin": "https://ailleurs.example", "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 400


# --- rate limit and configuration ----------------------------------------------------------


async def test_public_gets_are_rate_limited(world, frozen):
    limits = RateLimits(
        public_search="60/minute/ip",
        public_get="2/minute/ip",
        public_reports="5/hour/ip",
        oai="30/minute/ip",
        private_per_user="600/minute",
        archive_preview="30/minute",
    )
    engine = _engine(world, "public_reader")
    app = main_public_api.build_app(engine, cursors=CursorCodec([KEY]), rate_limits=limits)
    transport = httpx.ASGITransport(app=app, client=("198.51.100.4", 4000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        statuses = [(await http.get(f"{PREFIX}/organizations")).status_code for _ in range(3)]
        third = await http.get(f"{PREFIX}/organizations")
    await engine.dispose()
    assert statuses == [200, 200, 429]
    _problem(third, 429, "RATE_LIMITED")
    assert int(third.headers["Retry-After"]) >= 1


async def test_the_application_runs_from_the_public_settings_alone(
    world, frozen, tmp_path: Path, monkeypatch
):
    for name in list(os.environ):
        if name.startswith(("PRIVATE_", "S3_PRIVATE", "OPENBAO", "KEYCLOAK", "CLAMAV")):
            monkeypatch.delenv(name)

    def secret(name: str, value: str) -> str:
        path = tmp_path / name
        path.write_text(value, encoding="utf-8")
        return str(path)

    env = {
        "KIMOKO_ENVIRONMENT": "test",
        "KIMOKO_PUBLIC_URL": "https://portail.example",
        "KIMOKO_APP_URL": "https://app.example",
        "PUBLIC_DATABASE_READER_URL": (
            f"postgresql://public_reader@{world.host}:{world.port}/kimoko_public"
        ),
        "PUBLIC_DATABASE_READER_PASSWORD_FILE": secret("pw", world.passwords["public_reader"]),
        "S3_ENDPOINT": "http://127.0.0.1:9",
        "S3_PRESIGN_ENDPOINT": "http://127.0.0.1:9",
        "KIMOKO_STORAGE_BUCKET_PUBLIC": "public",
        "S3_PUBLIC_READER_ACCESS_KEY_FILE": secret("ak", "reader"),
        "S3_PUBLIC_READER_SECRET_KEY_FILE": secret("sk", "reader-secret"),
        "CURSOR_HMAC_KEY_FILE": secret("cursor", "c" * 40),
        "REPORT_CHALLENGE_KEY_FILE": secret("report", "r" * 40),
        "RATE_LIMITS": (
            '{"public_search": "60/minute/ip", "public_get": "300/minute/ip",'
            ' "public_reports": "5/hour/ip", "oai": "30/minute/ip",'
            ' "private_per_user": "600/minute", "archive_preview": "30/minute"}'
        ),
        "KIMOKO_OAI_ADMIN_EMAIL": "oai@example.org",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    app = main_public_api.create_app(load(PublicApiSettings))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        listed = await http.get(f"{PREFIX}/publications", params={"limit": 1})
        walked = await http.get(
            f"{PREFIX}/publications", params={"limit": 1, "cursor": listed.json()["next_cursor"]}
        )
        ready = await http.get(f"{PREFIX}/ready")
        identify = await http.get("/oai", params={"verb": "Identify"})
    assert listed.status_code == walked.status_code == 200
    assert identify.status_code == 200
    assert "<baseURL>https://portail.example/oai</baseURL>" in identify.text
    assert ready.status_code == 503  # nothing listens on the bucket endpoint
    assert ready.json()["checks"] == {"database": "ok", "bucket": "unavailable"}
