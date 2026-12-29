# ruff: noqa: F811  (fixtures imported by name)
"""What the supervision of the platform gives away (E13.5b, ADR 0094; INV-4, INV-5, INV-9).

The canary organisation is started by the real service of `kimoko bootstrap-canary` (an
archived page sealed for real, a page in construction). The supervisor and the operator read
`GET /platform/anomalies` and `GET /platform/metrics`: the canary organisation is counted and
marked `is_canary`, but no canary (the fixed word nor any random part drawn by the service) and
no identifier of its document, pages, blocks or files appears in the responses, nor in the
technical logs captured during the calls.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from structlog.testing import capture_logs

from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.fixtures.identity import owner_connection
from tests.integration.admin.test_canary_organization import REQUEST, canary_service
from tests.integration.identity.test_me_api import _headers, _platform_role, _user_id
from tests.security.test_canary_leak import _assert_clean, _secrets

pytestmark = pytest.mark.docker

ROUTES = (f"{PREFIX}/platform/anomalies", f"{PREFIX}/platform/metrics")


async def _content_ids(env: ArchiveEnv, organization_id: UUID) -> set[str]:
    """Every identifier of a content of the canary organisation (document, pages, blocks,
    files), read back as its owner in the organisation's scope."""
    conn = await owner_connection(env.pg)
    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.current_org_id', $1, true)", str(organization_id)
            )
            rows = await conn.fetch(
                "SELECT id FROM app.document UNION ALL SELECT id FROM app.page"
                " UNION ALL SELECT id FROM app.block UNION ALL SELECT id FROM app.file_object"
            )
    finally:
        await conn.close()
    return {str(row["id"]) for row in rows}


async def test_no_canary_nor_content_identifier_comes_out_of_the_supervision(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    canary = await canary_service(archive_env).run(REQUEST)
    assert canary.archived_page_id is not None
    secrets = await _secrets(archive_env.pg, canary)
    identifiers = await _content_ids(archive_env, canary.organization_id)
    assert {str(canary.document_id), str(canary.archived_page_id)} <= identifiers
    for subject, role in (("sub-sup", "central_supervisor"), ("sub-op", "platform_operator")):
        await _platform_role(archive_env.pg, await _user_id(archive_env.sessions, subject), role)

    calls = [("sub-sup+mfa", ROUTES[0]), ("sub-sup+mfa", ROUTES[1]), ("sub-op+mfa", ROUTES[1])]
    with capture_logs() as logs:
        responses = [await archive_env.client.get(url, headers=_headers(s)) for s, url in calls]
    for response in responses:
        assert response.status_code == 200, response.text
        where = str(response.request.url)
        _assert_clean(response.text, secrets, where)
        for identifier in identifiers:
            assert identifier not in response.text, where
        canary_items = [
            item
            for item in response.json()["items"]
            if item["organization_id"] == str(canary.organization_id)
        ]
        assert [item["is_canary"] for item in canary_items] == [True], where
    metrics = {i["organization_id"]: i for i in responses[1].json()["items"]}
    assert metrics[str(canary.organization_id)]["archived_pages"] >= 1  # counted, not shown

    logged = repr(logs)
    _assert_clean(logged, secrets, "logs")
    for identifier in identifiers:
        assert identifier not in logged, "logs"
