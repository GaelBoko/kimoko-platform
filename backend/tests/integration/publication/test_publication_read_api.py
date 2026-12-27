# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`GET /publications`, `/publications/{id}` and `/history`, through the real private application
(E12.1c1, ADR 0085; H-21, R17; INV-4, INV-5).

Ben is the author of the document (organisation B); Ada another author, who reads the archived
document while its internal visibility is `org` (H-21); Cleo an archivist; Dan the administrator;
Eve a visitor; Fay an author of organisation C. The publication is written by SQL as the publisher
leaves it (`test_future_pages.published`).
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import Published, owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publications"
REASON = "Retrait demandé par la famille, contenu à revoir."
LINK = "https://portail.test/p/org-b/mouyondzi"


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


async def _get(world: World, path: str, subject: str, org: UUID = ORG_B, **params: object):
    return await world.client.get(f"{URL}{path}", params=params, headers=_headers(subject, org))


async def _act(world: World, action: str, publication_id: UUID, subject: str) -> httpx.Response:
    headers = _headers(subject, ORG_B) | {"Idempotency-Key": str(new_id())}
    body = {"reason": REASON} if action in ("withdraw", "suspend") else None
    return await world.client.post(f"{URL}/{publication_id}/{action}", json=body, headers=headers)


async def test_the_author_reads_the_list_and_the_detail(world: World):
    pub = await _online(world)

    listed = await _get(world, "", "sub-ben")
    detail = await _get(world, f"/{pub.publication_id}", "sub-ben")

    assert listed.status_code == 200, listed.text
    (item,) = listed.json()["items"]
    assert (item["id"], item["request_id"], item["document_id"]) == (
        str(pub.publication_id),
        str(pub.request_id),
        str(world.document),
    )
    assert (item["state"], item["public_slug"], item["public_url"]) == (
        "published",
        "mouyondzi",
        LINK,
    )
    assert item["public_title"] == "Mouyondzi, mémoire du village"
    assert listed.json()["next_cursor"] is None
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert detail.headers["ETag"].startswith('"')
    assert (body["download_terms"], body["include_future_pages"], body["license"]) == (
        "view_only",
        True,
        "CC-BY-4.0",  # the default licence of a request
    )
    (page,) = body["pages"]
    assert (page["page_id"], page["number"], page["is_full_page"], page["withdrawn_at"]) == (
        str(pub.pages[0]),
        1,
        True,
        None,
    )
    # Ben withdraws (author) but neither suspends nor resumes (administrator only).
    assert body["can"] == {"update": True, "withdraw": True, "suspend": False, "resume": False}


async def test_each_role_reads_according_to_document_read(world: World):
    """H-21: Ada reads the archived document of Ben (visibility `org`), so its publication; the
    archivist and the administrator read it; the visitor and organisation C do not (INV-5)."""
    pub = await _online(world)

    for subject in ("sub-ada", "sub-cleo+mfa", "sub-dan+mfa"):
        listed = await _get(world, "", subject)
        assert [i["id"] for i in listed.json()["items"]] == [str(pub.publication_id)], subject
        assert (await _get(world, f"/{pub.publication_id}", subject)).status_code == 200, subject
    admin = (await _get(world, f"/{pub.publication_id}", "sub-dan+mfa")).json()["can"]
    assert admin == {"update": True, "withdraw": True, "suspend": True, "resume": False}
    ada = (await _get(world, f"/{pub.publication_id}", "sub-ada")).json()["can"]
    assert ada == {"update": False, "withdraw": False, "suspend": False, "resume": False}

    assert (await _get(world, "", "sub-eve")).json()["items"] == []
    assert (await _get(world, f"/{pub.publication_id}", "sub-eve")).status_code == 404
    other = await _get(world, "", "sub-fay", ORG_C)
    assert (other.status_code, other.json()["items"]) == (200, [])
    for path in (f"/{pub.publication_id}", f"/{pub.publication_id}/history"):
        assert (await _get(world, path, "sub-fay", ORG_C)).status_code == 404


async def test_a_restricted_document_hides_its_publication_from_another_author(world: World):
    pub = await _online(world)
    await owner_sql(
        world, "UPDATE app.document SET internal_visibility = 'restricted' WHERE id = $1",
        world.document,
    )  # fmt: skip

    assert (await _get(world, "", "sub-ada")).json()["items"] == []
    assert (await _get(world, f"/{pub.publication_id}", "sub-ada")).status_code == 404
    assert (await _get(world, f"/{pub.publication_id}/history", "sub-ada")).status_code == 404
    assert (await _get(world, f"/{pub.publication_id}", "sub-ben")).status_code == 200


async def test_an_unknown_publication_is_a_404(world: World):
    await _online(world)

    assert (await _get(world, f"/{new_id()}", "sub-ben")).status_code == 404


async def test_the_filters_and_the_pages_of_the_list(world: World):
    first = await _online(world)
    await _act(world, "withdraw", first.publication_id, "sub-ben")
    second = await published(world)  # a new request on the same document, published later

    by_state = await _get(world, "", "sub-ben", state="withdrawn")
    assert [i["id"] for i in by_state.json()["items"]] == [str(first.publication_id)]
    wrong = await _get(world, "", "sub-ben", state="gone")
    assert wrong.status_code == 422
    by_document = await _get(world, "", "sub-ben", document_id=str(new_id()))
    assert by_document.json()["items"] == []

    one = await _get(world, "", "sub-ben", limit=1)
    assert [i["id"] for i in one.json()["items"]] == [str(second.publication_id)]
    cursor = one.json()["next_cursor"]
    assert cursor is not None
    two = await _get(world, "", "sub-ben", limit=1, cursor=cursor)
    assert [i["id"] for i in two.json()["items"]] == [str(first.publication_id)]
    assert two.json()["next_cursor"] is None
    # The withdrawn publication has no public link any more.
    assert two.json()["items"][0]["public_url"] is None
    # A cursor of another query is refused.
    refused = await _get(world, "", "sub-ben", limit=1, cursor=cursor, state="published")
    assert refused.status_code == 400


async def test_a_suspended_publication_has_no_public_link(world: World):
    pub = await _online(world)
    assert (await _act(world, "suspend", pub.publication_id, "sub-dan+mfa")).status_code == 202

    body = (await _get(world, f"/{pub.publication_id}", "sub-dan+mfa")).json()

    assert (body["state"], body["public_url"]) == ("suspended", None)
    assert body["can"] == {"update": True, "withdraw": True, "suspend": False, "resume": True}


async def test_the_etag_follows_the_version_of_the_publication(world: World):
    pub = await _online(world)
    before = (await _get(world, f"/{pub.publication_id}", "sub-ben")).headers["ETag"]
    again = (await _get(world, f"/{pub.publication_id}", "sub-ben")).headers["ETag"]

    assert (await _act(world, "suspend", pub.publication_id, "sub-dan+mfa")).status_code == 202
    after = (await _get(world, f"/{pub.publication_id}", "sub-ben")).headers["ETag"]

    assert before == again
    assert after != before


async def test_the_history_shows_the_reason_only_to_who_may_authorise(world: World):
    """Ben (author) and Dan (administrator) authorise: they read the reason; Ada and Cleo (the
    document is not an institutional holding) see the entry without it."""
    pub = await _online(world)
    assert (await _act(world, "suspend", pub.publication_id, "sub-dan+mfa")).status_code == 202
    assert (await _act(world, "withdraw", pub.publication_id, "sub-ben")).status_code == 202

    for subject in ("sub-ben", "sub-dan+mfa"):
        history = await _get(world, f"/{pub.publication_id}/history", subject)
        assert history.status_code == 200, history.text
        items = history.json()["items"]
        assert [i["event"] for i in items] == ["SUSPENDED", "WITHDRAWN"]
        assert all(i["details"] == {"reason": REASON} for i in items), subject
        assert items[0]["actor_id"] == str(world.people["sub-dan"])
    for subject in ("sub-ada", "sub-cleo+mfa"):
        history = await _get(world, f"/{pub.publication_id}/history", subject)
        items = history.json()["items"]
        assert [i["event"] for i in items] == ["SUSPENDED", "WITHDRAWN"], subject
        assert all(i["details"] == {} for i in items), subject
        assert REASON not in history.text


async def test_the_history_is_paged(world: World):
    pub = await _online(world)
    assert (await _act(world, "suspend", pub.publication_id, "sub-dan+mfa")).status_code == 202
    assert (await _act(world, "resume", pub.publication_id, "sub-dan+mfa")).status_code == 202

    one = await _get(world, f"/{pub.publication_id}/history", "sub-ben", limit=1)
    assert [i["event"] for i in one.json()["items"]] == ["SUSPENDED"]
    cursor = one.json()["next_cursor"]
    two = await _get(world, f"/{pub.publication_id}/history", "sub-ben", limit=1, cursor=cursor)
    assert [i["event"] for i in two.json()["items"]] == ["RESUMED"]
    assert two.json()["next_cursor"] is None
