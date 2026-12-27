# ruff: noqa: F811  (fixtures imported by name)
"""What the reading of the publications gives away (E12.1c1, ADR 0085; INV-4, INV-5, INV-9).

Ben publishes two documents of organisation B: a restricted one, whose title and slug carry a
canary, and a readable one, which he withdraws with a canary reason. Then Ada (another author of
B, who does not read the restricted document, H-21), Cleo (archivist: she reads both, but may not
authorise the publication of a personal holding) and Fay (organisation C) read every list,
detail and history they can reach: no canary in any response. The rights stand in the statement
(INV-4): a filter on the restricted document gives an empty list, not a refusal that names it.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.documents.conftest import client, people  # noqa: F401
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publications"
TITLE_CANARY = "canarilectureprivee"
REASON_CANARY = "Motif canarimotifretrait que seul qui autorise peut lire."


async def _restricted_publication(world: World) -> UUID:
    """A second document of Ben, restricted, archived and published under a canary slug."""
    readable = world.document
    created = await world.client.post(
        f"{PREFIX}/documents",
        json={"title": TITLE_CANARY, "internal_visibility": "restricted"},
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )
    assert created.status_code == 201, created.text
    world.document = UUID(created.json()["id"])
    try:
        await world.page(_text("page du fonds restreint"))
        pub = await published(world)
        await owner_sql(
            world, "UPDATE app.publication SET public_slug = $2 WHERE id = $1",
            pub.publication_id, TITLE_CANARY,
        )  # fmt: skip
        return pub.publication_id
    finally:
        world.document = readable


async def test_no_canary_in_what_other_members_read(world: World):
    await world.page(_text("une page publiée"))
    readable = await published(world)
    withdrawn = await world.client.post(
        f"{URL}/{readable.publication_id}/withdraw",
        json={"reason": REASON_CANARY},
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )
    assert withdrawn.status_code == 202, withdrawn.text
    hidden = await _restricted_publication(world)

    responses: list[httpx.Response] = []
    for subject, org in (("sub-ada", ORG_B), ("sub-fay", ORG_C)):
        headers = _headers(subject, org)
        responses += [
            await world.client.get(URL, headers=headers),
            await world.client.get(URL, params={"document_id": str(hidden)}, headers=headers),
            await world.client.get(f"{URL}/{hidden}", headers=headers),
            await world.client.get(f"{URL}/{hidden}/history", headers=headers),
            await world.client.get(f"{URL}/{readable.publication_id}", headers=headers),
            await world.client.get(f"{URL}/{readable.publication_id}/history", headers=headers),
        ]
    cleo = _headers("sub-cleo+mfa", ORG_B)
    responses.append(
        await world.client.get(f"{URL}/{readable.publication_id}/history", headers=cleo)
    )

    for response in responses:
        assert TITLE_CANARY not in response.text, response.request.url
        assert "canarimotifretrait" not in response.text, response.request.url
    # Ada reads the withdrawn publication of the readable document, never the hidden one.
    (ada_list, ada_filtered, ada_hidden, ada_hidden_history, ada_detail, ada_history) = responses[
        :6
    ]
    assert [i["id"] for i in ada_list.json()["items"]] == [str(readable.publication_id)]
    assert ada_filtered.json()["items"] == []
    assert (ada_hidden.status_code, ada_hidden_history.status_code) == (404, 404)
    assert (ada_detail.status_code, ada_history.status_code) == (200, 200)
    assert all(r.status_code in (200, 404) for r in responses[6:12])
    assert responses[6].json()["items"] == []  # organisation C reads nothing of B (INV-5)
    # The author, who may authorise, does read his reason: the canary is really there.
    own = await world.client.get(
        f"{URL}/{readable.publication_id}/history", headers=_headers("sub-ben", ORG_B)
    )
    assert "canarimotifretrait" in own.text
