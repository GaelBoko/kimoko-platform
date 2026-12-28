# ruff: noqa: F811  (fixtures imported by name)
"""After a consent is revoked, nothing of its page comes out any more, end to end (E12.3,
ADR 0087; H-11, INV-1, INV-3, INV-9).

Organisation B publishes two pages through the real publisher, the real public copy maker and a
real MinIO bucket `public` (the set-up of `test_canary_leak.py`); a consent on the second page is
revoked and the handler of `ConsentRevoked` runs. Then the canary words of that page (they were
public, they must no longer be):

- appear in no row of any table of the public database;
- appear in no object of the bucket;
- appear in no response of the public API: page 2 is `404`, the search no longer finds it, the
  catalogue and OAI-PMH do not carry them; page 1 is still served.

The archived page is intact (INV-1).
"""

from __future__ import annotations

import io
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from pypdf import PdfWriter

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.provenance.api import ConsentRevoked
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.service import PublishTools, publish_ready_request
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_service import (
    FakeArchive,
    _archive,
    _no_positions,
    _page,
    _ready,
)
from tests.security.test_canary_leak import (  # noqa: F401
    PORTAL,
    PUBLIC,
    PublicSide,
    TextPdfRenderer,
    _get,
    _public_rows,
    _public_total,
    _weasyprint_available,
    public_api,
    public_side,
)

pytestmark = pytest.mark.docker

STAYS = "Mémoire du fleuve, page qui reste en ligne"
CANARY_WORD = "canarirevoque"
GONE = f"{CANARY_WORD} {new_id().hex[-16:]} visage reconnaissable"


def _blank_pdf() -> bytes:
    """A real one-page PDF: a whole page reuses its archived PDF, which the maker cleans."""
    writer = PdfWriter()
    writer.add_blank_page(595, 842)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


async def _archive_with_pdfs(world: World) -> FakeArchive:
    """The files of `_archive`, the PDFs among them made readable."""
    archive = await _archive(world)
    pdf = _blank_pdf()
    return FakeArchive(
        {
            page: [
                (file, media, role, pdf if media == "application/pdf" else data)
                for file, media, role, data in files
            ]
            for page, files in archive.files.items()
        }
    )


async def _publish_two(world: World, side: PublicSide) -> UUID:
    """Two pages published together; the source page of the second one."""
    await _page(world, _text(STAYS), recognized={0: STAYS})
    gone, _ = await _page(world, _text(GONE), recognized={0: GONE})
    request_id, run_id = await _ready(world)
    renderer = None if _weasyprint_available() else TextPdfRenderer()
    maker = PublicCopyMaker(renderer=renderer, timeout_seconds=60)  # type: ignore[arg-type]
    try:
        tools = PublishTools(
            maker=maker,
            archived=await _archive_with_pdfs(world),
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
    assert outcome.page_count == 2
    return gone


async def test_a_revoked_consent_leaves_nothing_of_its_page_public(
    archive_env: ArchiveEnv,
    world: World,
    public_side: PublicSide,
    public_api: httpx.AsyncClient,
) -> None:
    gone = await _publish_two(world, public_side)
    ((slug,),) = await _owner_public(public_side, "SELECT slug FROM pub.publication")
    page_url = f"{PUBLIC}/publications/org-b/{slug}"
    assert (await _get(public_api, f"{page_url}/pages/2")).status_code == 200
    assert await _public_total(public_api, CANARY_WORD) >= 1
    seals = await world.sql(
        "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
        " WHERE document_id = $1 ORDER BY number",
        world.document,
    )

    received: Any = type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None, public_zone=public_side.zone),  # type: ignore[arg-type]
            "event": ConsentRevoked(consent_id=new_id(), page_id=gone, block_id=None),
        },
    )()
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_consent_revoked(uow, received)

    # Public API: page 2 is gone, page 1 stays (no notice takes the number of page 2).
    assert (await _get(public_api, f"{page_url}/pages/2")).status_code == 404
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 200
    assert await _public_total(public_api, CANARY_WORD) == 0
    for response in (
        await _get(public_api, page_url),
        await _get(public_api, f"{page_url}/pages"),
        await _get(public_api, f"{PUBLIC}/publications"),
        await _get(public_api, f"{PUBLIC}/search", q=CANARY_WORD),
        await _get(public_api, "/oai", verb="ListRecords", metadataPrefix="oai_dc"),
    ):
        assert CANARY_WORD not in response.text.lower()

    # Public database and bucket.
    for row in await _public_rows(public_side.pg):
        assert CANARY_WORD not in row.lower(), row
    for key, data, _meta in await public_side.objects():
        assert CANARY_WORD.encode() not in data.lower(), key

    # INV-1: the archive is untouched.
    assert (
        await world.sql(
            "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
            " WHERE document_id = $1 ORDER BY number",
            world.document,
        )
        == seals
    )


async def _owner_public(side: PublicSide, sql: str) -> list[tuple[object, ...]]:
    conn = await asyncpg.connect(side.pg.dsn("app_owner", "kimoko_public"))
    try:
        return [tuple(r) for r in await conn.fetch(sql)]
    finally:
        await conn.close()
