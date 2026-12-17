"""`POST /pages/{id}/archive:preview` through the real private application (E5.3; R5, INV-4,
INV-6, INV-11). The renderer and the validator are doubles (the real ones are tested in
`test_rendition.py`); the database, rights, encryption and download link are real.

Canary: the title of Ben's draft must not appear in the token, nor in what Ada or Fay get.
"""

from __future__ import annotations

import base64
import json
import secrets
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr

from kimoko.core.db import create_engine, session_factory
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.core.security.action_tokens import ActionPurpose, ActionTokens
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.archiving.api import PageArchiveService, PageSealer
from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    Rendition,
    RenditionError,
    RenditionPage,
    ValidationReport,
)
from kimoko.modules.storage.api import (
    Bucket,
    FileDownloads,
    LocalKeyProvider,
    ObjectExistsError,
    ObjectInfo,
    ObjectNotFoundError,
    ObjectStore,
    OrganizationKeys,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _file, _text
from tests.integration.documents.test_pages_api import _add, _document, _invite, _mark_archived
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _headers,
    _StubVerifier,
)

pytestmark = pytest.mark.docker

CANARY = "canari-e53-titre-prive"
PDF = b"%PDF-1.7 double"
KEY = b"k" * 32


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[tuple[Bucket, str], bytes] = {}

    async def put_stream(
        self, bucket: Bucket, key: str, chunks: AsyncIterable[bytes], **_: object
    ) -> int:
        if (bucket, key) in self.objects:
            raise ObjectExistsError(key)
        self.objects[bucket, key] = b"".join([c async for c in chunks])
        return len(self.objects[bucket, key])

    async def get_stream(self, bucket: Bucket, key: str, **_: object) -> AsyncIterator[bytes]:
        if (bucket, key) not in self.objects:
            raise ObjectNotFoundError(key)
        yield self.objects[bucket, key]

    async def head(self, bucket: Bucket, key: str) -> ObjectInfo | None:
        found = self.objects.get((bucket, key))
        return None if found is None else ObjectInfo(len(found), "application/pdf")


@dataclass
class Renderer:
    calls: int = 0
    error: str | None = None
    seen: list[RenditionPage] = field(default_factory=list)

    async def render(self, page: RenditionPage, labels: PageLabels) -> bytes:
        return (await self.render_counted(page, labels)).pdf

    async def render_counted(self, page: RenditionPage, labels: PageLabels) -> Rendition:
        self.calls += 1
        self.seen.append(page)
        if self.error is not None:
            raise RenditionError(self.error)
        return Rendition(PDF, 2)


@dataclass
class Validator:
    outcome: str = "passed"

    async def validate(self, pdf: bytes) -> ValidationReport:
        return ValidationReport(self.outcome, "3b")  # type: ignore[arg-type]


@pytest.fixture
def renderer() -> Renderer:
    return Renderer()


@pytest.fixture
def validator() -> Validator:
    return Validator()


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def limits(request: pytest.FixtureRequest) -> dict[str, int]:
    return {"max": getattr(request, "param", 10_000_000)}


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
    renderer: Renderer,
    validator: Validator,
    store: MemoryStore,
    limits: dict[str, int],
) -> AsyncIterator[httpx.AsyncClient]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=3,
    )
    await _add_organization(pg, ORG_B, "org-b", "{}")
    await _add_organization(pg, ORG_C, "org-c", "{}")
    provider = LocalKeyProvider(secrets.token_bytes(48))
    keys = OrganizationKeys(provider)
    service = PageArchiveService(
        session_factory(engine),
        store=cast(ObjectStore, store),
        keys=keys,
        downloads=FileDownloads(cast(ObjectStore, store), keys),
        renderer=renderer,  # type: ignore[arg-type]
        validator=validator,  # type: ignore[arg-type]
        tokens=ActionTokens([KEY]),
        sealer=PageSealer(
            store=cast(ObjectStore, store),
            provider=provider,
            software_version="0.1.0",
            renderer="weasyprint-63",
        ),  # not used by the preview
        max_page_bytes=limits["max"],
        timeout_seconds=5,
    )
    app = build_app(
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
        object_store=cast(ObjectStore, store),
        key_provider=provider,
        page_archive=service,
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield http
    finally:
        await engine.dispose()


async def _complete_page(client: httpx.AsyncClient, **more: Any) -> str:
    """A draft that passes the seven checks (sources accepted as « Non sourcé »)."""
    document_id = await _document(client)
    body = {
        "title": CANARY,
        "author_label": "Ben",
        "unsourced_accepted": True,
        "blocks": [_text("Un texte.")],
    } | more
    created = await _add(client, document_id, **body)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def _preview(
    client: httpx.AsyncClient, page_id: str, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/pages/{page_id}/archive:preview", headers=_headers(subject, org)
    )


def _outcomes(body: dict[str, Any]) -> dict[str, str]:
    return {c["code"]: c["outcome"] for c in body["checks"]}


def _claims(token: str) -> dict[str, Any]:
    payload = token.split(".")[1]
    return cast(
        dict[str, Any], json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    )


async def test_a_complete_page_gets_its_preview_and_a_token(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    renderer: Renderer,
    store: MemoryStore,
    kimoko_postgres_at_head: KimokoPostgres,
):
    page_id = await _complete_page(client)
    response = await _preview(client, page_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["can_archive"] is True
    assert set(_outcomes(body).values()) == {"passed"}
    assert [c["code"] for c in body["checks"]][-1] == "pdfa_valid"
    assert body["next_number"] == 1
    assert body["preview"]["page_count"] == 2
    assert body["warning_text"]
    # The token binds the draft, the preview and the person, and carries no content.
    claims = _claims(body["archive_token"])
    assert claims["page_id"] == page_id
    assert claims["uid"] == str(people["sub-ben"])
    assert claims["preview_sha256"] == body["preview"]["sha256"]
    assert CANARY not in body["archive_token"]
    ActionTokens([KEY]).verify(
        body["archive_token"], ActionPurpose.ARCHIVE,
        organization_id=ORG_B, user_id=people["sub-ben"],
    )  # fmt: skip
    # The link serves the encrypted preview, decrypted, and the object at rest is not the PDF.
    link = await client.get(body["preview"]["pdf_url"])
    assert link.status_code == 200
    assert link.content == PDF
    assert all(PDF not in stored for stored in store.objects.values())
    # Nothing business-wise changed: the page is still a draft, no `page_seal`.
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            assert await conn.fetchval("SELECT state::text FROM app.page") == "draft"
            assert await conn.fetchval("SELECT count(*) FROM app.page_seal") == 0
    finally:
        await conn.close()


async def test_a_failed_check_gives_a_preview_but_no_token(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    page_id = await _complete_page(client, title="", unsourced_accepted=False)
    body = (await _preview(client, page_id)).json()
    outcomes = _outcomes(body)
    assert outcomes["title_present"] == "failed"
    assert outcomes["source_or_unsourced_accepted"] == "failed"
    assert outcomes["pdfa_valid"] == "passed"  # the representation is still produced
    assert body["can_archive"] is False
    assert body["archive_token"] is None
    assert body["token_expires_at"] is None
    assert body["preview"] is not None
    failed = next(c for c in body["checks"] if c["code"] == "title_present")
    assert failed["message"]


async def test_a_page_without_content_renders_nothing_and_skips_the_pdf_check(
    client: httpx.AsyncClient, people: dict[str, UUID], renderer: Renderer
):
    page_id = await _complete_page(client, blocks=[])
    body = (await _preview(client, page_id)).json()
    assert _outcomes(body)["at_least_one_block"] == "failed"
    assert _outcomes(body)["pdfa_valid"] == "skipped"  # never a success (INV-11)
    assert body["can_archive"] is False
    assert body["archive_token"] is None
    assert body["preview"] is None
    assert renderer.calls == 0


@pytest.mark.parametrize(
    ("validator_outcome", "expected"), [("failed", "failed"), ("error", "error")]
)
async def test_a_validator_that_does_not_pass_is_never_a_success(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    validator: Validator,
    validator_outcome: str,
    expected: str,
):
    validator.outcome = validator_outcome
    body = (await _preview(client, await _complete_page(client))).json()
    assert _outcomes(body)["pdfa_valid"] == expected
    assert body["can_archive"] is False
    assert body["archive_token"] is None
    assert body["preview"] is None


async def test_a_render_that_overruns_is_a_503_with_retry_after(
    client: httpx.AsyncClient, people: dict[str, UUID], renderer: Renderer
):
    renderer.error = "timeout"
    response = await _preview(client, await _complete_page(client))
    assert response.status_code == 503
    assert response.json()["code"] == "PREVIEW_TIMEOUT"


async def test_an_unreadable_image_is_a_failed_check_not_an_error_page(
    client: httpx.AsyncClient, people: dict[str, UUID], renderer: Renderer
):
    renderer.error = "image_unreadable"
    body = (await _preview(client, await _complete_page(client))).json()
    assert _outcomes(body)["pdfa_valid"] == "failed"


@pytest.mark.parametrize("limits", [10], indirect=True)  # the test file counts 1000 bytes
async def test_files_beyond_the_ceiling_are_refused_before_any_work(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    renderer: Renderer,
    kimoko_postgres_at_head: KimokoPostgres,
    limits: dict[str, int],
):
    file_id = await _file(kimoko_postgres_at_head, people["sub-ben"])
    page_id = await _complete_page(client, blocks=[{"type": "image", "file_id": file_id}])
    response = await _preview(client, page_id)
    assert response.status_code == 413
    assert response.json()["code"] == "PAGE_TOO_LARGE"
    assert renderer.calls == 0


async def test_a_draft_that_changes_changes_the_hash_the_token_binds(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    page_id = await _complete_page(client)
    first = _claims((await _preview(client, page_id)).json()["archive_token"])
    again = _claims((await _preview(client, page_id)).json()["archive_token"])
    assert first["draft_hash"] == again["draft_hash"]
    etag = (
        await client.get(f"{PREFIX}/pages/{page_id}", headers=_headers("sub-ben", ORG_B))
    ).headers["ETag"]
    edited = await client.patch(
        f"{PREFIX}/pages/{page_id}",
        json={"title": "Autre titre"},
        headers=_headers("sub-ben", ORG_B) | {"If-Match": etag},
    )
    assert edited.status_code == 200, edited.text
    after = _claims((await _preview(client, page_id)).json()["archive_token"])
    assert after["draft_hash"] != first["draft_hash"]


async def test_a_draft_is_invisible_to_others_and_other_organisations(
    client: httpx.AsyncClient, people: dict[str, UUID], renderer: Renderer
):
    page_id = await _complete_page(client)
    for subject, org in (("sub-ada", ORG_B), ("sub-fay", ORG_C)):
        response = await _preview(client, page_id, subject, org)
        assert response.status_code == 404, (subject, response.text)
        assert CANARY not in response.text
    assert (await _preview(client, str(new_id()))).status_code == 404
    assert renderer.calls == 0


async def test_a_guest_cannot_archive(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    page_id = await _complete_page(client)
    document_id = str(
        (await client.get(f"{PREFIX}/pages/{page_id}", headers=_headers("sub-ben", ORG_B))).json()[
            "document_id"
        ]
    )
    await _invite(kimoko_postgres_at_head, document_id, people["sub-eve"], people["sub-ben"])
    response = await _preview(client, page_id, "sub-eve")
    assert response.status_code == 403  # a guest reads the draft but holds no `page.archive`
    assert CANARY not in response.text


async def test_an_archived_page_is_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    page_id = await _complete_page(client)
    document_id = str(
        (await client.get(f"{PREFIX}/pages/{page_id}", headers=_headers("sub-ben", ORG_B))).json()[
            "document_id"
        ]
    )
    await _mark_archived(kimoko_postgres_at_head, document_id, page_id, people["sub-ben"])
    response = await _preview(client, page_id)
    assert response.status_code == 409
    assert response.json()["code"] == "PAGE_SEALED"
