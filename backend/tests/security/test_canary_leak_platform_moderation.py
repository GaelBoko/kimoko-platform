# ruff: noqa: F811  (fixtures imported by name)
"""The operator's moderation, end to end (E13.5c, ADR 0095; API-11, H-12, API-17, INV-1, INV-3,
INV-9): what the administrator's suspension does, from the platform context.

Organisation B publishes a page (a kept block, an excluded canary block) through the real
publisher, the real public copy maker and a real MinIO bucket `public` (`test_canary_leak.py`).
The platform operator finds it by its slugs and suspends it through the service; the handler of
`PublicationSuspended` deletes the public copy: the kept words leave the public API, the excluded
canary never appears. The operator resumes it; `publication.republish` makes the recorded copy
again: the publication is back, the canary still absent. The moves answer with no document
identifier and no title; the archived page is intact (INV-1).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.tenancy import TenantContext
from kimoko.modules.identity.api import SECOND_FACTOR
from kimoko.modules.publication.policies import register_policies
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.publisher.ending import clear_public_copy
from kimoko.modules.publication.publisher.rebuild import republish_publication
from kimoko.modules.publication.publisher.service import PublishTools
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.identity.test_me_api import ORG_B, _platform_role, _user_id
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_service import _archive, _no_positions
from tests.security.test_canary_leak import (  # noqa: F401
    EXCLUDED_SECRET,
    EXCLUDED_WORD,
    PORTAL,
    PUBLIC,
    PublicSide,
    TextPdfRenderer,
    _get,
    _public_rows,
    _public_total,
    _publish_b,
    _weasyprint_available,
    public_api,
    public_side,
)
from tests.security.test_canary_leak_suspension import GONE, _owner_public

pytestmark = pytest.mark.docker

REASON = "Signalement transmis à l'exploitant de la plateforme."
CANARIES = (EXCLUDED_WORD, EXCLUDED_SECRET)


async def _operator(world: World) -> AccessPolicy:
    user = await _user_id(world.sessions, "sub-op")
    await _platform_role(world.pg, user, "platform_operator")
    registry = PolicyRegistry()
    register_policies(registry)
    context = TenantContext.for_platform(user, ["platform_operator"], mfa=True)
    return AccessPolicy(context, registry, SECOND_FACTOR)


@contextmanager
def _maker() -> Iterator[PublicCopyMaker]:
    renderer = None if _weasyprint_available() else TextPdfRenderer()
    maker = PublicCopyMaker(renderer=renderer, timeout_seconds=60)  # type: ignore[arg-type]
    try:
        yield maker
    finally:
        maker.close()


async def _no_canary(api: httpx.AsyncClient, side: PublicSide, *responses: httpx.Response) -> None:
    for word in CANARIES:
        for response in responses:
            assert word not in response.text, word
        for row in await _public_rows(side.pg):
            assert word not in row, row
        for _key, body, _head in await side.objects():
            assert word.encode() not in body
        assert await _public_total(api, word) == 0


async def test_the_operator_suspends_and_resumes_without_leaking(
    archive_env: ArchiveEnv,
    world: World,
    public_side: PublicSide,
    public_api: httpx.AsyncClient,
) -> None:
    await _publish_b(world, public_side)
    ((slug,),) = await _owner_public(public_side, "SELECT slug FROM pub.publication")
    page_url = f"{PUBLIC}/publications/org-b/{slug}"
    seals = await world.sql(
        "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
        " WHERE document_id = $1 ORDER BY number",
        world.document,
    )
    service = PublicationLifecycleService(world.sessions)
    operator = await _operator(world)

    found = await service.find_by_platform(operator, "org-b", str(slug))
    suspended = await service.suspend_by_platform(operator, found.publication_id, REASON)
    assert (suspended.state.value, suspended.ended_at) == ("suspended", None)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        cleared = await clear_public_copy(
            uow, public_side.zone, organization_id=ORG_B, publication_id=found.publication_id
        )
    assert cleared is not None

    assert (await _get(public_api, page_url)).status_code == 404
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 404
    assert await _public_total(public_api, "marché") == 0
    search = await _get(public_api, f"{PUBLIC}/search", q="marché")
    for word in GONE:
        assert word not in search.text
    assert await public_side.objects() == []
    await _no_canary(public_api, public_side, search)

    resumed = await service.resume_by_platform(operator, found.publication_id)
    assert resumed.state.value == "published"
    with _maker() as maker:
        tools = PublishTools(
            maker=maker,
            archived=await _archive(world),
            word_positions=_no_positions,
            oai_domain="kimoko.test",
            portal_url=PORTAL,
        )
        async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
            assert await republish_publication(
                uow, public_side.zone, tools, ORG_B, found.publication_id
            )

    page = await _get(public_api, page_url)
    assert page.status_code == 200
    assert (await _get(public_api, f"{page_url}/pages/1")).status_code == 200
    assert await _public_total(public_api, "marché") >= 1
    await _no_canary(public_api, public_side, page, await _get(public_api, f"{page_url}/pages/1"))

    # The moves name no document and no title; the archive is untouched (INV-1).
    for moved in (suspended, resumed):
        assert set(moved.__slots__) == {"publication_id", "request_id", "state", "ended_at"}
    assert (
        await world.sql(
            "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
            " WHERE document_id = $1 ORDER BY number",
            world.document,
        )
        == seals
    )
