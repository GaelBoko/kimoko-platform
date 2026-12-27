# ruff: noqa: F811  (fixtures imported by name)
"""While a publication is suspended, nothing of it comes out, end to end (E12.1b, ADR 0084;
H-12, API-17, INV-1, INV-3, INV-9): no public mention of the moderation.

Organisation B publishes a page through the real publisher, the real public copy maker and a real
MinIO bucket `public` (the set-up of `test_canary_leak.py`), then its administrator suspends it
through the service; the handler of `PublicationSuspended` deletes the public copy. Then the words
of the kept block (the canary here: they were public, they must no longer be):

- appear in no row of any table of the public database, but the inactive `pub.publication` row
  and the OAI record marked deleted without metadata;
- appear in no object of the bucket, which holds nothing of the publication any more;
- appear in no response of the public API: the publication and its page are `404`, the search and
  the catalogue no longer find it, OAI-PMH serves it as deleted.

The public counters go back down, the private file records are not marked deleted (the
publication may be resumed) and the archived page is intact (INV-1).
"""

from __future__ import annotations

from uuid import UUID

import asyncpg
import httpx
import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.publication.publisher.ending import clear_public_copy
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.security.test_canary_leak import (  # noqa: F401
    PUBLIC,
    PublicSide,
    _get,
    _public_rows,
    _public_total,
    _publish_b,
    public_api,
    public_side,
)

pytestmark = pytest.mark.docker

# Words of the kept block only (`KEPT`): not in the document title (`Mouyondzi`), which the
# inactive `pub.publication` row keeps.
GONE = ("marché", "bloc gardé")
REASON = "Signalement reçu, contenu à vérifier par la modération."


async def test_a_suspended_publication_leaves_nothing_public(
    archive_env: ArchiveEnv,
    world: World,
    public_side: PublicSide,
    public_api: httpx.AsyncClient,
) -> None:
    await _publish_b(world, public_side)
    ((publication_id, slug),) = [
        (UUID(str(r[0])), str(r[1]))
        for r in await _owner_public(public_side, "SELECT id, slug FROM pub.publication")
    ]
    page_url = f"{PUBLIC}/publications/org-b/{slug}"
    assert (await _get(public_api, page_url)).status_code == 200
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 200
    assert await _public_total(public_api, "marché") >= 1
    assert await public_side.objects()
    seals = await world.sql(
        "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
        " WHERE document_id = $1 ORDER BY number",
        world.document,
    )

    await PublicationLifecycleService(world.sessions).suspend(
        world.policy("sub-dan", "org_admin"), publication_id, REASON
    )
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        cleared = await clear_public_copy(
            uow, public_side.zone, organization_id=ORG_B, publication_id=publication_id
        )
    assert cleared is not None
    assert cleared.marked_files == 0

    # Public API (API-17).
    assert (await _get(public_api, page_url)).status_code == 404
    assert (await _get(public_api, f"{page_url}/pages")).status_code == 404
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 404
    assert await _public_total(public_api, "marché") == 0
    catalogue = await _get(public_api, f"{PUBLIC}/publications")
    assert all(item["slug"] != slug for item in catalogue.json()["items"])
    search = await _get(public_api, f"{PUBLIC}/search", q="marché")
    for word in GONE:
        assert word not in catalogue.text
        assert word not in search.text
    listed = await _get(public_api, "/oai", verb="ListIdentifiers", metadataPrefix="oai_dc")
    assert 'status="deleted"' in listed.text
    records = await _get(public_api, "/oai", verb="ListRecords", metadataPrefix="oai_dc")
    for word in GONE:
        assert word not in records.text

    # Public database: only the inactive publication and the deleted OAI record remain.
    for row in await _public_rows(public_side.pg):
        for word in GONE:
            assert word not in row, row
    assert await _owner_public(public_side, "SELECT id FROM pub.publication WHERE is_active") == []
    for sql in (
        "SELECT 1 FROM pub.page",
        "SELECT 1 FROM pub.block",
        "SELECT 1 FROM pub.search_entry",
    ):
        assert await _owner_public(public_side, sql) == [], sql
    assert (
        await _owner_public(
            public_side,
            "SELECT 1 FROM pub.oai_record WHERE NOT is_deleted OR metadata_dc IS NOT NULL",
        )
        == []
    )

    # Public bucket: nothing left.
    assert await public_side.objects() == []

    # The private records stay whole, for a resumption.
    marks = await world.sql("SELECT deleted_at FROM app.public_representation")
    assert marks
    assert all(r["deleted_at"] is None for r in marks)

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
