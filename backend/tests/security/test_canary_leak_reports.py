# ruff: noqa: F811  (the fixtures are imported by name)
"""Canary of the reports (E12.2a, ADR 0086; INV-9, ARCH-07).

A visitor learns nothing from the report form: a report naming an unknown, withdrawn or
unpublished page gets the very answer of a report on a published page, and nothing is written.
And what a visitor wrote never comes back through the public API: the canary of a report is
nowhere in its answers.
"""

from __future__ import annotations

import httpx
import pytest

from kimoko.core.clock import FrozenClock
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.public_api.test_reports_api import (  # noqa: F401
    PATH,
    _body,
    _post,
    _reports,
    _token,
    client,
    frozen,
    world,
)

pytestmark = pytest.mark.docker

CANARY = "CANARYREPORT9310XQ"


async def test_the_report_form_tells_nothing_and_nothing_leaks_back(
    client: httpx.AsyncClient, frozen: FrozenClock, world: KimokoPostgres
):
    answers = []
    for publication, page in (
        ("fonds-r/vivant", 3),  # published
        ("fonds-r/vivant", 99),  # no such page
        ("fonds-r/retire", 3),  # withdrawn
        ("fonds-x/secret", 1),  # never published
    ):
        body = _body(
            await _token(client, frozen),
            publication=publication,
            page_number=page,
            message=CANARY,
            contact=f"{CANARY}@example.org",
        )
        response = await _post(client, body)
        answers.append((response.status_code, response.text, response.headers.get("cache-control")))
    assert len(set(answers)) == 1
    assert len(await _reports(world)) == 1  # the published page only

    for path in (
        "/public/v1/publications",
        "/public/v1/publications/fonds-r/vivant",
        "/public/v1/publications/fonds-r/vivant/pages",
        "/public/v1/search?q=CANARYREPORT9310XQ",
        "/oai?verb=ListRecords&metadataPrefix=oai_dc",
    ):
        response = await client.get(path)
        assert CANARY not in response.text, path
    assert (await client.get(f"{PATH}/challenge")).status_code == 200
