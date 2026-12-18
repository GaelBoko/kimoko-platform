"""Conversion of an import into pages, and what archiving does with the result (E7.2c; R11).

INV-1, INV-5, INV-6, INV-11. The real PostgreSQL and MinIO, the real pypdf, Pillow and pypdfium2 in
processes of their own; LibreOffice is replaced by a fake (the real one is exercised in the image
of `worker-ingest`, `test_libreoffice_real.py`). Canary: what the file says is in no journal entry,
no `error_code`, no object key, and the stored pages are encrypted at rest.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import secrets
import zipfile
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from uuid import UUID

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.archiving.services.import_results import ImportConversionResults
from kimoko.modules.ingestion.domain.conversion import ConversionError
from kimoko.modules.ingestion.providers.image_import import ImageImport
from kimoko.modules.ingestion.providers.pypdf_splitter import PypdfSplitter
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.services.import_conversion import (
    ORIGINAL_UNAVAILABLE,
    ConvertedImport,
    ImportConversion,
)
from kimoko.modules.storage.api import Bucket, FileRole, FixityService, OrganizationKeys
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf, text_pdf
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Env,
    _rows,
    _working_file,
    client,
    env,
    store,
)
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _document
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

CANARY = "canari-e72c-contenu-prive"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ACTOR = AuditActor.system_actor("system:test")


class FakeOffice:
    def __init__(self, pdf: bytes) -> None:
        self.pdf = pdf
        self.calls = 0

    async def version(self) -> str:
        return "fake-1"

    async def to_pdf(self, data: bytes, media_type: str, *, timeout_seconds: float) -> bytes:
        self.calls += 1
        return self.pdf


@dataclass
class Providers:
    office: FakeOffice
    splitter: PypdfSplitter
    images: ImageImport
    maker: WebpDerivatives


@pytest.fixture
def providers() -> Any:
    found = Providers(
        FakeOffice(blank_pdf(2)),
        PypdfSplitter(timeout_seconds=120),
        ImageImport(timeout_seconds=120),
        WebpDerivatives(workers=1, timeout_seconds=120),
    )
    yield found
    found.splitter.close()
    found.images.close()
    found.maker.close()


def _png(color: str | tuple[int, int, int] | None = None) -> bytes:
    """A small PNG; a fresh colour by default (the store outlives the tests, not the session)."""
    buffer = BytesIO()
    fresh = tuple(secrets.token_bytes(3)) if color is None else color
    Image.new("RGB", (30, 20), fresh).save(buffer, format="PNG")
    return buffer.getvalue()


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _docx(*, macro: bool = False) -> bytes:
    parts = {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:document/>"}
    if macro:
        parts["word/vbaProject.bin"] = b"\xd0\xcf\x11\xe0"
    return _zip(parts)


@dataclass
class Import:
    id: UUID
    original_file_id: UUID
    media_type: str


async def _converting_import(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
    content: bytes,
    media_type: str,
    extension: str,
) -> Import:
    """An import as E7.3 leaves it for `ImportUploaded`: the original clean in `working`, the
    import `converting`."""
    user = people["sub-ben"]
    content += b"" if media_type != "application/pdf" else b"\n%" + secrets.token_hex(8).encode()
    original = await _working_file(
        env, sessions, pg, user, content,
        media_type=media_type, role=FileRole.IMPORT_ORIGINAL, extension=extension,
    )  # fmt: skip
    document_id = UUID(await _document(env.client))
    import_id = new_id()
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
        " original_format, created_by) VALUES ($1, $2, $3, $4, $5, $6)",
        import_id, ORG_B, document_id, original, media_type, user,
    )  # fmt: skip
    for state in ("scanning", "converting"):
        await _owner_sql(
            pg,
            ORG_B,
            "UPDATE app.imported_file SET state = $2::text::app.import_state WHERE id = $1",
            import_id,
            state,
        )
    return Import(import_id, original, media_type)


def _conversion(env: Env, providers: Providers) -> ImportConversion:
    return ImportConversion(
        office=providers.office,
        splitter=providers.splitter,
        images=providers.images,
        maker=providers.maker,
        store=env.store,
        provider=env.provider,
    )


async def _convert(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    providers: Providers,
    item: Import,
) -> ConvertedImport:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await _conversion(env, providers).convert(
            uow,
            ORG_B,
            imported_file_id=item.id,
            original_file_id=item.original_file_id,
            original_format=item.media_type,
        )


async def _apply(
    sessions: async_sessionmaker[AsyncSession], item: Import, c: ConvertedImport
) -> bool:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await ImportConversionResults().converted(
            uow,
            ACTOR,
            ORG_B,
            item.id,
            rendition_file_id=c.rendition_file_id,
            engine=c.conversion_engine,
            page_rendition_file_ids=c.page_rendition_file_ids,
            page_preview_file_ids=c.page_preview_file_ids,
        )


async def _fail(sessions: async_sessionmaker[AsyncSession], item: Import, code: str) -> bool:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await ImportConversionResults().failed(uow, ACTOR, ORG_B, item.id, error_code=code)


async def _state(pg: KimokoPostgres, item: Import) -> Any:
    rows = await _rows(
        pg,
        "SELECT state::text, page_count, conversion_engine, error_code, rendition_file_id"
        " FROM app.imported_file WHERE id = $1",
        item.id,
    )
    return rows[0]


async def _content(env: Env, sessions: async_sessionmaker[AsyncSession], file_id: UUID) -> bytes:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        found = await FixityService(env.store, OrganizationKeys(env.provider)).examine(
            uow, ORG_B, file_id, keep_content=True
        )
    assert found.ok
    assert found.content is not None
    return found.content


async def _import_files(pg: KimokoPostgres, item: Import) -> list[Any]:
    return await _rows(
        pg,
        "SELECT bucket::text, role::text, encryption, scan_state::text, media_type, object_key,"
        " id FROM app.file_object WHERE object_key LIKE $1 ORDER BY object_key",
        f"%/{item.id}/%",
    )


# --- The conversions ------------------------------------------------------------------------


async def test_a_pdf_becomes_one_page_and_one_thumbnail_each_that_the_review_can_read(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    pdf = text_pdf("premiere", "deuxieme", "troisieme")
    item = await _converting_import(env, sessions, pg, people, pdf, "application/pdf", "pdf")

    converted = await _convert(env, sessions, providers, item)
    assert await _apply(sessions, item, converted) is True

    state = await _state(pg, item)
    assert (state["state"], state["page_count"]) == ("awaiting_review", 3)
    assert state["rendition_file_id"] == converted.rendition_file_id
    assert state["conversion_engine"].startswith("pypdf-")
    assert "pypdfium2-" in state["conversion_engine"]
    previews = await _rows(
        pg,
        "SELECT page_index, rendition_file_id, preview_file_id FROM app.import_page_preview"
        " WHERE imported_file_id = $1 ORDER BY page_index",
        item.id,
    )
    assert [p["page_index"] for p in previews] == [1, 2, 3]
    assert tuple(p["rendition_file_id"] for p in previews) == converted.page_rendition_file_ids
    assert tuple(p["preview_file_id"] for p in previews) == converted.page_preview_file_ids
    page_2 = await _content(env, sessions, converted.page_rendition_file_ids[1])
    assert page_2.startswith(b"%PDF")
    thumbnail = await _content(env, sessions, converted.page_preview_file_ids[1])
    assert thumbnail.startswith(b"RIFF")  # WebP
    # The rendition of the whole import is the original, as is.
    original = await _content(env, sessions, item.original_file_id)
    assert await _content(env, sessions, converted.rendition_file_id) == original


async def test_the_stored_files_are_encrypted_clean_and_in_the_right_buckets(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(
        env, sessions, pg, people, text_pdf(CANARY, "suite"), "application/pdf", "pdf"
    )
    await _convert(env, sessions, providers, item)

    files = await _import_files(pg, item)
    assert {(f["bucket"], f["role"]) for f in files} == {
        ("working", "import_rendition"),
        ("derivatives", "thumbnail"),
    }
    for f in files:
        assert (f["encryption"], f["scan_state"]) == ("org_dek", "clean")
        assert CANARY not in f["object_key"]
        raw = b"".join(
            [c async for c in env.store.get_stream(Bucket(f["bucket"]), f["object_key"])]
        )
        assert CANARY.encode() not in raw  # encrypted at rest


async def test_an_image_is_one_page(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    image = _png()
    item = await _converting_import(env, sessions, pg, people, image, "image/png", "png")

    converted = await _convert(env, sessions, providers, item)
    assert await _apply(sessions, item, converted)

    assert (await _state(pg, item))["page_count"] == 1
    assert await _content(env, sessions, converted.page_rendition_file_ids[0]) == image
    assert (await _state(pg, item))["conversion_engine"].startswith("pillow-")


async def test_a_zip_of_images_gives_its_pages_in_natural_order(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    red, green, blue = _png("red"), _png("green"), _png("blue")
    archive = _zip({"p10.png": blue, "p1.png": red, "p2.png": green})
    item = await _converting_import(env, sessions, pg, people, archive, "application/zip", "zip")

    converted = await _convert(env, sessions, providers, item)
    assert await _apply(sessions, item, converted)

    pages = [await _content(env, sessions, f) for f in converted.page_rendition_file_ids]
    assert pages == [red, green, blue]


async def test_an_office_file_goes_through_the_converter_and_is_split(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(env, sessions, pg, people, _docx(), DOCX, "docx")

    converted = await _convert(env, sessions, providers, item)
    assert await _apply(sessions, item, converted)

    state = await _state(pg, item)
    assert state["page_count"] == 2
    assert state["conversion_engine"].startswith("libreoffice-fake-1 + pypdf-")
    assert providers.office.calls == 1
    # The rendition of an office import is the converted PDF.
    assert (await _content(env, sessions, converted.rendition_file_id)).startswith(b"%PDF")


# --- What is refused ------------------------------------------------------------------------


async def test_an_office_file_with_a_macro_never_reaches_the_converter(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(env, sessions, pg, people, _docx(macro=True), DOCX, "docx")

    with pytest.raises(ConversionError) as error:
        await _convert(env, sessions, providers, item)

    assert error.value.code == "macros_present"
    assert providers.office.calls == 0  # INV-11: refused, not converted "anyway"
    assert await _import_files(pg, item) == []  # nothing is stored for a refused file


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (lambda: encrypted_pdf("secret", "pw"), "encrypted"),
        (lambda: _zip({"a.png": _png(), "b.txt": b"x"}), "zip_unsupported_entry"),
    ],
)
async def test_a_file_that_cannot_be_converted_fails_the_import_with_a_code_and_stores_nothing(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
    make: Any,
    code: str,
):
    pg = kimoko_postgres_at_head
    content = make()
    media_type = "application/zip" if code.startswith("zip") else "application/pdf"
    item = await _converting_import(
        env, sessions, pg, people, content, media_type, "zip" if code.startswith("zip") else "pdf"
    )

    with pytest.raises(ConversionError) as error:
        await _convert(env, sessions, providers, item)
    assert error.value.code == code
    assert await _fail(sessions, item, error.value.code) is True

    state = await _state(pg, item)
    assert (state["state"], state["error_code"]) == ("failed", code)
    assert await _import_files(pg, item) == []
    entries = await _rows(
        pg,
        "SELECT details::text AS details FROM app.audit_log WHERE operation ="
        " 'IMPORT_CONVERSION_FAILED' AND object_id = $1",
        item.id,
    )
    assert len(entries) == 1
    assert code in entries[0]["details"]


async def test_an_original_that_is_not_there_is_a_failure_of_the_import_not_of_the_job(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(env, sessions, pg, people, _png(), "image/png", "png")
    missing = Import(item.id, new_id(), item.media_type)

    with pytest.raises(ConversionError) as error:
        await _convert(env, sessions, providers, missing)
    assert error.value.code == ORIGINAL_UNAVAILABLE


async def test_a_type_an_import_does_not_accept_is_refused_before_anything_is_read(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(env, sessions, pg, people, _png(), "image/png", "png")
    with pytest.raises(ConversionError) as error:
        await _convert(env, sessions, providers, Import(item.id, new_id(), "image/svg+xml"))
    assert error.value.code == "unsupported"


async def test_the_page_limit_of_the_organisation_applies(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    await _owner_sql(
        pg,
        ORG_B,
        'UPDATE app.organization SET settings = \'{"import": {"max_pages": 2}}\'::jsonb'
        " WHERE id = $1",
        ORG_B,
    )
    try:
        item = await _converting_import(
            env, sessions, pg, people, blank_pdf(3), "application/pdf", "pdf"
        )
        with pytest.raises(ConversionError) as error:
            await _convert(env, sessions, providers, item)
        assert error.value.code == "too_many_pages"
    finally:
        await _owner_sql(
            pg, ORG_B, "UPDATE app.organization SET settings = '{}'::jsonb WHERE id = $1", ORG_B
        )


# --- Idempotence and the effect on archiving -----------------------------------------------


async def test_converting_again_finds_the_same_files_and_applying_again_changes_nothing(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(
        env, sessions, pg, people, blank_pdf(2), "application/pdf", "pdf"
    )

    first = await _convert(env, sessions, providers, item)
    second = await _convert(env, sessions, providers, item)
    assert second == first  # content-addressed: the same records
    expected = {*first.page_rendition_file_ids, *first.page_preview_file_ids}
    expected.add(first.rendition_file_id)
    assert len(await _import_files(pg, item)) == len(expected)

    assert await _apply(sessions, item, first) is True
    assert await _apply(sessions, item, first) is False  # no longer `converting`
    previews = await _rows(
        pg, "SELECT 1 FROM app.import_page_preview WHERE imported_file_id = $1", item.id
    )
    assert len(previews) == 2
    entries = await _rows(
        pg,
        "SELECT 1 FROM app.audit_log WHERE operation = 'IMPORT_CONVERTED' AND object_id = $1",
        item.id,
    )
    assert len(entries) == 1


async def test_a_result_for_an_import_that_is_not_converting_is_ignored(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(
        env, sessions, pg, people, blank_pdf(1), "application/pdf", "pdf"
    )
    assert await _fail(sessions, item, "unreadable") is True
    converted = await _convert(env, sessions, providers, item)

    assert await _apply(sessions, item, converted) is False  # `failed` is final (ADR 0047)
    assert (await _state(pg, item))["state"] == "failed"


async def test_the_journal_of_a_conversion_carries_no_content(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    providers: Providers,
):
    pg = kimoko_postgres_at_head
    item = await _converting_import(
        env, sessions, pg, people, text_pdf(CANARY), "application/pdf", "pdf"
    )
    await _apply(sessions, item, await _convert(env, sessions, providers, item))

    entries = await _rows(
        pg, "SELECT details::text AS details FROM app.audit_log WHERE object_id = $1", item.id
    )
    assert entries
    assert all(CANARY not in entry["details"] for entry in entries)
