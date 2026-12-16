"""`GET /pages/{id}/text` and `GET /pages/{id}/derived-files/{file_id}:download-url` on the real
database and a real MinIO (E6.5, ADR 0046; INV-4, INV-5).

A page is sealed, its text and derivatives are made as the workers make them, then read back
through the API. Canary: the text of a page is served to a reader of that page only, and a link is
given for a file of that page only.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from collections.abc import AsyncIterator
from io import BytesIO
from uuid import UUID

import httpx
import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.ingestion.providers.pypdf_extractor import PypdfExtractor
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.repositories import page_text
from kimoko.modules.ingestion.services.derivatives import PageDerivatives
from kimoko.modules.ingestion.services.recognition import PageRecognition
from tests.fixtures.pdfs import text_pdf
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Env,
    client,
    env,
    store,
)
from tests.integration.archiving.test_recognize_ocr import _page_with
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e65-texte-du-pdf"


@pytest.fixture
async def workers() -> AsyncIterator[tuple[PypdfExtractor, WebpDerivatives]]:
    extractor = PypdfExtractor(workers=1, timeout_seconds=60)
    maker = WebpDerivatives(workers=1, timeout_seconds=120)
    yield extractor, maker
    extractor.close()
    maker.close()


def _png(width: int, height: int) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


async def _processed_page(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
) -> UUID:
    """A sealed page of Ben: an image, then a PDF saying `CANARY`; text and derivatives made."""
    extractor, maker = workers
    page = await _page_with(
        env, sessions, pg, people, ("image", _png(2000, 1000)), ("pdf", text_pdf(CANARY))
    )
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        await PageRecognition(
            store=env.store, provider=env.provider, extractor=extractor
        ).recognize(uow, ORG_B, page)
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        await PageDerivatives(maker, store=env.store, provider=env.provider).make(uow, ORG_B, page)
    return page


async def _get(env: Env, page: UUID, subject: str = "sub-ben", org: UUID = ORG_B) -> httpx.Response:
    return await env.client.get(f"{PREFIX}/pages/{page}/text", headers=_headers(subject, org))


async def _link(
    env: Env, page: UUID, file_id: UUID, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await env.client.get(
        f"{PREFIX}/pages/{page}/derived-files/{file_id}:download-url",
        headers=_headers(subject, org),
    )


async def test_the_text_and_the_derivatives_are_read_block_by_block_in_order(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
):
    page = await _processed_page(env, sessions, kimoko_postgres_at_head, people, workers)
    response = await _get(env, page)
    assert response.status_code == 200, response.text
    body = response.json()
    image, pdf = body["blocks"]
    assert (image["position"], image["type"], pdf["position"], pdf["type"]) == (
        1, "image", 2, "pdf",
    )  # fmt: skip
    assert image["text"] is None  # no engine reads an image here: not an error
    assert sorted(d["kind"] for d in image["derivatives"]) == ["light_copy", "thumbnail"]
    assert {d["media_type"] for d in image["derivatives"]} == {"image/webp"}
    assert all(d["size_bytes"] > 0 for d in image["derivatives"])
    assert CANARY in pdf["text"]["plain_text"]
    assert pdf["text"]["engine"] == "pdf-text-layer"
    assert [d["kind"] for d in pdf["derivatives"]] == ["thumbnail"]


async def test_only_the_current_text_is_served(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
):
    page = await _processed_page(env, sessions, kimoko_postgres_at_head, people, workers)
    first = (await _get(env, page)).json()["blocks"][1]
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        await page_text.insert_current(
            uow.session, ORG_B, text_id=new_id(), page_id=page,
            block_id=UUID(first["block_id"]), engine="fake", engine_version="2",
            plain_text="texte plus récent", quality_score=0.5,
        )  # fmt: skip
    again = (await _get(env, page)).json()["blocks"][1]["text"]
    assert (again["engine"], again["plain_text"]) == ("fake", "texte plus récent")


async def test_a_derived_file_is_given_by_a_short_link_that_serves_its_clear_content(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
):
    page = await _processed_page(env, sessions, kimoko_postgres_at_head, people, workers)
    derived = (await _get(env, page)).json()["blocks"][0]["derivatives"][0]
    link = await _link(env, page, UUID(derived["file_id"]))
    assert link.status_code == 200, link.text
    served = await env.client.get(link.json()["url"])
    assert served.status_code == 200
    assert served.content[:4] == b"RIFF"  # decrypted
    assert b"WEBP" in served.content[:16]


async def test_a_file_of_another_page_or_unknown_has_no_link(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
):
    pg = kimoko_postgres_at_head
    page = await _processed_page(env, sessions, pg, people, workers)
    other = await _processed_page(env, sessions, pg, people, workers)
    foreign = UUID((await _get(env, other)).json()["blocks"][0]["derivatives"][0]["file_id"])
    assert (await _link(env, page, foreign)).status_code == 404
    assert (await _link(env, page, new_id())).status_code == 404


async def test_only_a_reader_of_an_archived_page_reads_its_text(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    workers: tuple[PypdfExtractor, WebpDerivatives],
):
    pg = kimoko_postgres_at_head
    page = await _processed_page(env, sessions, pg, people, workers)
    derived = UUID((await _get(env, page)).json()["blocks"][0]["derivatives"][0]["file_id"])

    refused = await _get(env, page, "sub-fay", ORG_C)  # INV-5
    assert refused.status_code == 404
    assert CANARY not in refused.text
    assert (await _link(env, page, derived, "sub-fay", ORG_C)).status_code == 404
    assert (await _get(env, page, "sub-ada")).status_code == 200  # H-21: archived, same org

    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.document SET internal_visibility = 'restricted'"
        " WHERE id = (SELECT document_id FROM app.page WHERE id = $1)",
        page,
    )
    restricted = await _get(env, page, "sub-ada")  # INV-4
    assert restricted.status_code == 404
    assert CANARY not in restricted.text
    assert (await _link(env, page, derived, "sub-ada")).status_code == 404

    created = await _add(env.client, await _document(env.client), title="Brouillon")
    draft = UUID(created.json()["id"])
    refused = await _get(env, draft)
    assert (refused.status_code, refused.json()["code"]) == (409, "PAGE_NOT_ARCHIVED")
    assert (await _get(env, draft, "sub-ada")).status_code == 404  # not her draft
