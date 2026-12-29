"""`GET` and `PUT /admin/processing-register` (E13.5a; SEC-16, INV-5, INV-6, ADR 0096).

Real private application, role `app_rw`. The administrator (second factor) reads and replaces the
register of the active organisation; `If-Match` is required (`428`, `412 VERSION_CONFLICT`); the
journal holds counts only, never a name, a purpose or a category.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from kimoko.core.audit import AuditOperation
from kimoko.main_api import PREFIX
from tests.fixtures.audit import journal
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.admin import test_audit_verify_api as base
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

# The application and the people of the audit tests (organisations B and C), shared as fixtures.
client = base.client
people = base.people

URL = f"{PREFIX}/admin/processing-register"
UPDATED = AuditOperation.PROCESSING_REGISTER_UPDATED.value
CANARY = "CANARY-REGISTER-7731"


def _activity(name: str, **changes: object) -> dict[str, object]:
    return {
        "name": name,
        "purpose": f"Finalité {CANARY}",
        "legal_basis": "Intérêt légitime",
        "data_categories": ["identité", "contact"],
        "retention": "3 ans",
    } | changes


async def _put(
    client: httpx.AsyncClient,
    items: list[dict[str, object]],
    etag: str | None,
    who: str = "sub-ada+mfa",
) -> httpx.Response:
    headers = _headers(who, ORG_B)
    if etag is not None:
        headers["If-Match"] = etag
    return await client.put(URL, headers=headers, json={"items": items})


async def test_the_administrator_replaces_the_register_by_a_diff(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    first = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))
    assert (first.status_code, first.json()["items"]) == (200, [])

    created = await _put(
        client, [_activity("Comptes"), _activity("Archives")], first.headers["etag"]
    )
    assert created.status_code == 200
    assert [i["name"] for i in created.json()["items"]] == ["Archives", "Comptes"]
    assert created.headers["etag"] != first.headers["etag"]
    kept = {i["name"]: i["id"] for i in created.json()["items"]}

    # Change one, drop one, add one; the unchanged row keeps its identifier.
    items = [_activity("Comptes", retention="5 ans"), _activity("Newsletter")]
    replaced = await _put(client, items, created.headers["etag"])
    body = replaced.json()["items"]
    assert [i["name"] for i in body] == ["Comptes", "Newsletter"]
    assert body[0]["id"] == kept["Comptes"]
    assert body[0]["retention"] == "5 ans"
    assert body[0]["updated_by"] == str(people["sub-ada"])

    # Same content again: nothing written, same version.
    same = await _put(client, items, replaced.headers["etag"])
    assert same.headers["etag"] == replaced.headers["etag"]

    entries = [e for e in await journal(kimoko_postgres_at_head, ORG_B) if e.operation == UPDATED]
    assert [dict(e.details) for e in entries] == [
        {"count": 2, "added": 2, "removed": 0, "changed": 0},
        {"count": 2, "added": 1, "removed": 1, "changed": 1},
    ]
    assert CANARY not in str([e.details for e in entries])


async def test_if_match_is_required_and_checked(client: httpx.AsyncClient, people: dict[str, UUID]):
    first = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))
    missing = await _put(client, [_activity("Comptes")], None)
    assert (missing.status_code, missing.json()["code"]) == (428, "PRECONDITION_REQUIRED")
    assert (await _put(client, [_activity("Comptes")], first.headers["etag"])).status_code == 200
    stale = await _put(client, [_activity("Autre")], first.headers["etag"])
    assert (stale.status_code, stale.json()["code"]) == (412, "VERSION_CONFLICT")
    current = (await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))).headers["etag"]
    assert stale.json()["server_version"] == current


@pytest.mark.parametrize(
    "item",
    [
        _activity("  "),
        _activity("X", purpose=" "),
        _activity("X", data_categories=[]),
        _activity("X", data_categories=[" "]),
        _activity("X", retention=""),
        {**_activity("X"), "extra": 1},
    ],
)
async def test_an_invalid_register_is_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], item: dict[str, object]
):
    etag = (await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))).headers["etag"]
    response = await _put(client, [item], etag)
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


async def test_two_lines_of_the_same_name_are_refused(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    etag = (await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))).headers["etag"]
    response = await _put(client, [_activity("Comptes"), _activity(" Comptes ")], etag)
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


async def test_only_an_administrator_with_second_factor(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    no_mfa = await client.get(URL, headers=_headers("sub-ada", ORG_B))
    assert (no_mfa.status_code, no_mfa.json()["code"]) == (403, "MFA_REQUIRED")
    for token in ("sub-ben+mfa", "sub-op+mfa"):
        read = await client.get(URL, headers=_headers(token, ORG_B))
        assert read.status_code in (403, 404), token
    author = await _put(client, [_activity("Comptes")], '"x"', who="sub-ben+mfa")
    assert (author.status_code, author.json()["code"]) == (403, "FORBIDDEN_ACTION")
    missing = await client.get(URL, headers=_headers("sub-ada+mfa"))
    assert (missing.status_code, missing.json()["code"]) == (400, "ORGANIZATION_REQUIRED")


async def test_registers_of_two_organisations_are_apart(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    etag = (await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))).headers["etag"]
    await _put(client, [_activity("Comptes")], etag)

    other = await client.get(URL, headers=_headers("sub-cy+mfa", ORG_C))
    assert (other.status_code, other.json()["items"]) == (200, [])
    # An administrator of B cannot address C's register: C is unknown to them (INV-5).
    foreign = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_C))
    assert foreign.status_code == 404
    assert CANARY not in other.text + foreign.text
    assert not [e for e in await journal(kimoko_postgres_at_head, ORG_C) if e.operation == UPDATED]
