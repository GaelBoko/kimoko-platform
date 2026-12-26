# ruff: noqa: F811, S608  (fixtures imported by name; table names read from information_schema)
"""Canary anti-leak test, end to end (E11.8, ROAD-05, SEC-19; dossier-technique.md §12.4;
INV-3, INV-4, INV-5, INV-9).

The canary organisation is started by the real service of `kimoko bootstrap-canary` (archived
page sealed for real, page in construction). Organisation B publishes a page with a kept block
and an excluded canary block through the real publisher, with the real public copy maker (the
partial page is a real PDF) and a real MinIO bucket `public`. Then no canary (the fixed word
`kimokocanari` nor any of the random parts drawn by the service) may appear:

- in any response of the public API (catalogue, organisations, publications, pages, page, word
  positions, citation, search, the six OAI-PMH verbs, every cursor followed);
- in any row of any table of the public database (the list is read from `information_schema`,
  so a future table is covered without touching this test);
- in any object of the public bucket (raw bytes, object metadata, text and metadata of PDFs);
- in the private search of a member of another organisation.

The counters a third party sees (`total_estimate`, public and private) for a word the canary
content shares are the same before and after the canary organisation exists.
"""

from __future__ import annotations

import io
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID
from xml.etree import ElementTree as ET

import asyncpg
import httpx
import pytest
from pydantic import SecretStr
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from kimoko import main_public_api
from kimoko.core import db
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX
from kimoko.modules.admin.api import CANARY_WORD, CanaryResult
from kimoko.modules.archiving.api import PageLabels, RenditionPage
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.publisher.bucket import PublicBucket
from kimoko.modules.publication.publisher.service import PublishTools, publish_ready_request
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.public_api.bucket import PublicReaderBucket
from kimoko.public_api.oai_protocol import Repository
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.fixtures.identity import owner_connection
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.admin.test_canary_organization import REQUEST, canary_service
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    WHOLE,
    World,
    _block_item,
    world,
)
from tests.integration.publication.test_publisher_service import (
    FakePurger,
    _archive,
    _no_positions,
    _page,
    _ready,
)

pytestmark = pytest.mark.docker

BUCKET = "t-public-canary"
KEY = b"c" * 32
PORTAL = "https://portail.kimoko.test"
PUBLIC = "/public/v1"
SHARED_WORD = "mémoire"  # in the kept block and in every canary block: the counters' witness
KEPT = "Mémoire du marché de Mouyondzi, bloc gardé"
EXCLUDED_SECRET = new_id().hex[-16:]  # the random tail of a UUIDv7
# Not the canary word: B's author legitimately finds the excluded block in B's private search.
EXCLUDED_WORD = "canariexclu"
EXCLUDED = f"{EXCLUDED_WORD} {EXCLUDED_SECRET} mémoire exclue"
_HEX = re.compile(rf"{CANARY_WORD} ([0-9a-f]{{16}})")


# --- A renderer that needs no Pango ----------------------------------------------------------


def _weasyprint_available() -> bool:
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):  # Pango missing: WeasyPrint only runs in the image
        return False
    return True


def _texts(node: object) -> list[str]:
    if isinstance(node, dict):
        own = [node["text"]] if isinstance(node.get("text"), str) else []
        return own + [t for child in node.get("content", []) for t in _texts(child)]
    return []


class TextPdfRenderer:
    """Where Pango is missing (a developer's Windows), a real PDF of everything it is given:
    title, labels, mention and every block's text, both drawn on the page and in the document
    metadata. A block the publisher wrongly hands over would therefore reach the bucket. The real
    WeasyPrint rendering of a partial page is in `test_public_copy_maker.py`; the rest of the
    public copy maker (cleaning, thumbnail) is the real one here."""

    async def render(self, page: RenditionPage, labels: PageLabels) -> bytes:
        lines = [page.title, page.author_label or "", page.excerpt or ""]
        lines += [t for block in page.blocks for t in _texts(block.text_content or {})]
        writer = PdfWriter()
        pdf_page = writer.add_blank_page(595, 842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        pdf_page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        body = b"BT /F1 11 Tf 50 800 Td 14 TL "
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            body += b"(" + escaped.encode("cp1252", "replace") + b") ' "
        stream = DecodedStreamObject()
        stream.set_data(body + b"ET")
        pdf_page[NameObject("/Contents")] = writer._add_object(stream)
        writer.add_metadata({"/Title": page.title, "/Subject": " ".join(lines)})
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    def close(self) -> None:
        return None


# --- Fixtures ------------------------------------------------------------------------------


@dataclass
class PublicSide:
    zone: PublicZone
    minio: KimokoMinio
    pg: KimokoPostgres
    reader: PublicReaderBucket

    async def objects(self) -> list[tuple[str, bytes, dict[str, Any]]]:
        s3 = self.minio.client()
        found = []
        for item in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []):
            got = s3.get_object(Bucket=BUCKET, Key=item["Key"])
            head = {"ContentType": got.get("ContentType"), "Metadata": got.get("Metadata", {})}
            found.append((item["Key"], got["Body"].read(), head))
        return found


def _public_engine(pg: KimokoPostgres, role: str) -> Any:
    return db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
        pool_size=2,
    )


async def _empty_public(pg: KimokoPostgres, minio: KimokoMinio) -> None:
    conn = await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute(
            "TRUNCATE pub.search_entry, pub.block, pub.page, pub.oai_record,"
            " pub.publication, pub.organization CASCADE"
        )
    finally:
        await conn.close()
    s3 = minio.client()
    for item in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []):
        s3.delete_object(Bucket=BUCKET, Key=item["Key"])


@pytest.fixture
async def public_side(
    kimoko_postgres_at_head: KimokoPostgres, kimoko_minio: KimokoMinio
) -> AsyncIterator[PublicSide]:
    pg, minio = kimoko_postgres_at_head, kimoko_minio
    s3 = minio.client()
    if BUCKET not in {b["Name"] for b in s3.list_buckets().get("Buckets", [])}:
        s3.create_bucket(Bucket=BUCKET)
    await _empty_public(pg, minio)
    engine = _public_engine(pg, "publisher_writer")
    zone = PublicZone(
        engine=engine,
        sessions=db.session_factory(engine),
        bucket=PublicBucket(
            endpoint=minio.endpoint,
            bucket=BUCKET,
            access_key=minio.access_key,
            secret_key=minio.secret_key,
        ),
        purger=FakePurger(),
    )
    reader = PublicReaderBucket(
        endpoint=minio.endpoint,
        presign_endpoint=minio.endpoint,
        bucket=BUCKET,
        access_key=minio.access_key,
        secret_key=minio.secret_key,
    )
    try:
        yield PublicSide(zone, minio, pg, reader)
    finally:
        await engine.dispose()
        await _empty_public(pg, minio)


@pytest.fixture
async def public_api(public_side: PublicSide) -> AsyncIterator[httpx.AsyncClient]:
    engine = _public_engine(public_side.pg, "public_reader")
    app = main_public_api.build_app(
        engine,
        cursors=CursorCodec([KEY]),
        bucket=public_side.reader,
        portal_url=PORTAL,
        oai_repository=Repository("Kimoko test", f"{PORTAL}/oai", "oai@example.org"),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await engine.dispose()


# --- Helpers -------------------------------------------------------------------------------


async def _publish_b(world: World, side: PublicSide) -> None:
    """Organisation B publishes one page: a kept block and an excluded canary block (partial)."""
    _page_id, (_kept, excluded) = await _page(
        world, _text(KEPT), _text(EXCLUDED), recognized={0: KEPT, 1: EXCLUDED}
    )
    request_id, run_id = await _ready(world, (WHOLE, _block_item(excluded, excluded=True)))
    renderer = None if _weasyprint_available() else TextPdfRenderer()
    maker = PublicCopyMaker(renderer=renderer, timeout_seconds=60)  # type: ignore[arg-type]
    try:
        tools = PublishTools(
            maker=maker,
            archived=await _archive(world),
            word_positions=_no_positions,
            oai_domain="kimoko.test",
            portal_url=PORTAL,
        )
        async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
            outcome = await publish_ready_request(
                uow, side.zone, tools, organization_id=ORG_B, request_id=request_id, run_id=run_id
            )
    finally:
        maker.close()
    assert outcome is not None
    assert outcome.page_count == 1


async def _secrets(pg: KimokoPostgres, canary: CanaryResult) -> set[str]:
    """Every random part drawn by the service, read back from the private content."""
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.current_org_id', $1, true)", str(canary.organization_id)
            )
            texts = await conn.fetch(
                "SELECT d.title || ' ' || coalesce(d.description, '') FROM app.document d"
                " WHERE d.organization_id = $1"
                " UNION ALL SELECT p.title || ' ' || coalesce(p.author_label, '') FROM app.page p"
                " WHERE p.organization_id = $1"
                " UNION ALL SELECT b.text_plain FROM app.block b WHERE b.organization_id = $1",
                canary.organization_id,
            )
    finally:
        await conn.close()
    found = {m for row in texts for m in _HEX.findall(row[0] or "")}
    assert len(found) == 7  # title, description; 2 page titles, author label; 2 blocks
    return found


def _assert_clean(text: str, secrets: set[str], where: str) -> None:
    lowered = text.lower()
    assert CANARY_WORD not in lowered, where
    for secret in secrets:
        assert secret not in lowered, where


async def _get(api: httpx.AsyncClient, path: str, **params: Any) -> httpx.Response:
    response = await api.get(path, params=params)
    assert response.status_code in (200, 302, 404), (path, response.status_code, response.text)
    return response


async def _walk(api: httpx.AsyncClient, path: str, **params: Any) -> list[httpx.Response]:
    responses, cursor = [], None
    for _ in range(50):
        response = await _get(api, path, **params, **({"cursor": cursor} if cursor else {}))
        responses.append(response)
        if response.status_code != 200:
            break
        cursor = response.json().get("next_cursor")
        if cursor is None:
            break
    return responses


async def _public_total(api: httpx.AsyncClient, q: str) -> int:
    response = await _get(api, f"{PUBLIC}/search", q=q)
    return int(response.json()["total_estimate"])


async def _private_total(env: ArchiveEnv, subject: str, org: UUID, q: str) -> int:
    response = await env.client.get(
        f"{PREFIX}/search", params={"q": q, "state": "all"}, headers=_headers(subject, org)
    )
    assert response.status_code == 200, response.text
    return int(response.json()["total_estimate"])


async def _crawl(api: httpx.AsyncClient, secrets: set[str]) -> list[httpx.Response]:
    """Every public route, from the catalogue down to each page, and the six OAI-PMH verbs."""
    seen: list[httpx.Response] = []
    seen += await _walk(api, f"{PUBLIC}/organizations")
    org_slugs = {o["slug"] for r in seen for o in r.json()["items"]}
    assert org_slugs == {"org-b"}  # the canary organisation is not in the catalogue
    for slug in (*org_slugs, REQUEST.slug):
        seen.append(await _get(api, f"{PUBLIC}/organizations/{slug}"))
    listed = await _walk(api, f"{PUBLIC}/publications")
    seen += listed
    publications = [(p["org"]["slug"], p["slug"]) for r in listed for p in r.json()["items"]]
    assert len(publications) == 1
    for org, slug in publications:
        base = f"{PUBLIC}/publications/{org}/{slug}"
        seen.append(await _get(api, base))
        for order in ("number", "chronology"):
            pages = await _walk(api, f"{base}/pages", order=order)
            seen += pages
        numbers = {p["number"] for r in pages for p in r.json()["items"]}
        assert numbers
        for number in numbers:
            page = await _get(api, f"{base}/pages/{number}")
            seen.append(page)
            for block in page.json().get("blocks", []):
                position = block.get("position")
                if position is not None and block.get("media"):
                    seen.append(await _get(api, f"{base}/pages/{number}/blocks/{position}/media"))
            for kind in ("public_copy", "thumbnail", "light_copy"):
                seen.append(await _get(api, f"{base}/pages/{number}/files/{kind}"))
            seen.append(await _get(api, f"{base}/pages/{number}/positions"))
            seen.append(await _get(api, f"{PUBLIC}/cite/{org}/{slug}/{number}"))
    queries = (CANARY_WORD, EXCLUDED_WORD, SHARED_WORD, "brouillon", "archivée", "fonds", "exclue")
    for q in (*queries, *secrets):
        seen += await _walk(api, f"{PUBLIC}/search", q=q)
    seen += await _oai(api)
    return seen


async def _oai(api: httpx.AsyncClient) -> list[httpx.Response]:
    ns = {"o": "http://www.openarchives.org/OAI/2.0/"}
    seen = [
        await _get(api, "/oai", verb="Identify"),
        await _get(api, "/oai", verb="ListMetadataFormats"),
        await _get(api, "/oai", verb="ListSets"),
        await _get(api, "/oai", verb="ListRecords", metadataPrefix="oai_dc", set=REQUEST.slug),
    ]
    identifiers: list[str] = []
    for verb in ("ListIdentifiers", "ListRecords"):
        params: dict[str, str] = {"verb": verb, "metadataPrefix": "oai_dc"}
        for _ in range(50):
            response = await _get(api, "/oai", **params)
            seen.append(response)
            root = ET.fromstring(response.content)  # noqa: S314  # our own service's output
            identifiers += [e.text or "" for e in root.iterfind(".//o:header/o:identifier", ns)]
            token = root.find(".//o:resumptionToken", ns)
            if token is None or not token.text:
                break
            params = {"verb": verb, "resumptionToken": token.text}
    assert identifiers
    for identifier in set(identifiers):
        seen.append(
            await _get(
                api, "/oai", verb="GetRecord", identifier=identifier, metadataPrefix="oai_dc"
            )
        )
    return seen


async def _public_rows(pg: KimokoPostgres) -> list[str]:
    conn = await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))
    try:
        tables = await conn.fetch(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'pub' AND table_type = 'BASE TABLE'"
        )
        assert tables
        rows: list[str] = []
        for (table,) in tables:
            rows += [
                r[0] for r in await conn.fetch(f'SELECT row_to_json(t)::text FROM pub."{table}" t')
            ]
        return rows
    finally:
        await conn.close()


def _pdf_texts(data: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(data))
    texts = [page.extract_text() or "" for page in reader.pages]
    texts.append(repr(dict(reader.metadata or {})))
    xmp = reader.xmp_metadata
    if xmp is not None:
        texts.append(xmp.stream.get_data().decode("utf-8", "replace"))
    return texts


# --- The test ------------------------------------------------------------------------------


async def test_no_canary_ever_comes_out(
    archive_env: ArchiveEnv,
    world: World,
    public_side: PublicSide,
    public_api: httpx.AsyncClient,
    people: dict[str, UUID],
):
    await _publish_b(world, public_side)
    witnesses = (
        ("public", lambda: _public_total(public_api, SHARED_WORD)),
        ("ben", lambda: _private_total(archive_env, "sub-ben", ORG_B, SHARED_WORD)),
        ("fay", lambda: _private_total(archive_env, "sub-fay", ORG_C, SHARED_WORD)),
    )
    before = {name: await count() for name, count in witnesses}
    assert before["public"] >= 1
    assert before["ben"] >= 1

    canary = await canary_service(archive_env).run(REQUEST)
    assert canary.archived_page_id is not None
    assert canary.draft_page_id is not None
    private = await _secrets(archive_env.pg, canary)  # the canary organisation's
    secrets = private | {EXCLUDED_WORD, EXCLUDED_SECRET}  # what the public side never shows

    # Counters seen by a third party do not move (INV-9, dossier §12.4).
    assert {name: await count() for name, count in witnesses} == before

    # Public API, every route (INV-3, INV-9).
    for response in await _crawl(public_api, secrets):
        where = str(response.request.url)
        _assert_clean(response.text, secrets, where)
        _assert_clean(response.headers.get("location", ""), secrets, where)

    # Public database, every table and column.
    rows = await _public_rows(public_side.pg)
    assert any("Mouyondzi" in row for row in rows)  # the kept block is there
    for row in rows:
        _assert_clean(row, secrets, "pub")

    # Public bucket: bytes, metadata, PDF text and metadata.
    objects = await public_side.objects()
    pdfs = [data for _key, data, _head in objects if data.startswith(b"%PDF")]
    assert pdfs, "the partial page is a real PDF"
    assert any("Mouyondzi" in " ".join(_pdf_texts(pdf)) for pdf in pdfs)
    for key, data, head in objects:
        _assert_clean(key, secrets, key)
        _assert_clean(data.decode("latin-1"), secrets, key)
        _assert_clean(repr(head), secrets, key)
    for pdf in pdfs:
        for text in _pdf_texts(pdf):
            _assert_clean(text, secrets, "pdf")

    # Private search of members of other organisations, drafts included (INV-4, INV-5).
    for subject, org in (("sub-ben", ORG_B), ("sub-fay", ORG_C)):
        for q in (CANARY_WORD, *private):
            response = await archive_env.client.get(
                f"{PREFIX}/search", params={"q": q, "state": "all"}, headers=_headers(subject, org)
            )
            assert response.status_code == 200, response.text
            assert response.json()["items"] == [], (subject, q)
            _assert_clean(response.text, private, subject)
