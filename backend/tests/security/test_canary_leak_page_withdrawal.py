# ruff: noqa: F811  (fixtures imported by name)
"""After a page is withdrawn, only its notice is public, end to end (E12.4b2, ADR 0090; H-02,
INV-1, INV-3, INV-9).

Organisation B publishes two pages through the real publisher, the real public copy maker and a
real MinIO bucket `public` (the set-up of `test_canary_leak_consent_revocation.py`); the second
page is withdrawn and the handler of `PageWithdrawn` runs. Then the canary words of that page:

- appear in no row of any table of the public database;
- appear in no object of the bucket;
- appear in no response of the public API: page 2 answers `200` with the notice and no block,
  the search no longer finds it, the catalogue and OAI-PMH do not carry them.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.jobs import JobResources
from kimoko.modules.archiving.api import PageWithdrawn
from kimoko.modules.publication.publisher import handlers
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_page_withdrawn import NOTICE, _withdraw
from tests.security.test_canary_leak import (  # noqa: F401
    PUBLIC,
    PublicSide,
    _get,
    _public_rows,
    _public_total,
    public_api,
    public_side,
)
from tests.security.test_canary_leak_consent_revocation import (
    CANARY_WORD,
    _owner_public,
    _publish_two,
)

pytestmark = pytest.mark.docker


async def test_a_withdrawn_page_leaves_only_its_notice_public(
    archive_env: ArchiveEnv,
    world: World,
    public_side: PublicSide,
    public_api: httpx.AsyncClient,
) -> None:
    gone = await _publish_two(world, public_side)
    ((slug,),) = await _owner_public(public_side, "SELECT slug FROM pub.publication")
    page_url = f"{PUBLIC}/publications/org-b/{slug}"
    assert await _public_total(public_api, CANARY_WORD) >= 1

    withdrawal_id = await _withdraw(world, gone)
    received: Any = type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None, public_zone=public_side.zone),  # type: ignore[arg-type]
            "event": PageWithdrawn(
                page_id=gone,
                document_id=world.document,
                withdrawal_id=withdrawal_id,
                reason_code="personal_data",
                crypto_shred=False,
            ),
        },
    )()
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_page_withdrawn(uow, received)

    # Public API: page 2 is the notice only, page 1 stays.
    notice = await _get(public_api, f"{page_url}/pages/2")
    assert notice.status_code == 200
    assert notice.json()["withdrawn_notice"] == NOTICE
    assert notice.json()["blocks"] == []
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 200
    assert await _public_total(public_api, CANARY_WORD) == 0
    for response in (
        notice,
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
