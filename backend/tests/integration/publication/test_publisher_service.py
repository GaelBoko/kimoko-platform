# ruff: noqa: F811, S608  (the `world` fixture is imported by name; constant SQL of the test)
"""Publication of a `ready` request by the publisher (E11.3b3; ADR 0072; INV-3, INV-8, INV-9,
INV-11, H-23).

Real private and public databases (`app_rw`, `publisher_writer`); the archived files, the copy
maker, the bucket and the cache purge are fakes, so the test is about the service: what it reads,
what it refuses, what it writes and in which order. The real rendering is in
`tests/integration/publication/test_public_copy_maker.py` and the WeasyPrint script of E11.3b3.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

import asyncpg
import pytest
from pydantic import SecretStr

from kimoko.core import db
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.archiving.api import ExaminedFile, ExaminedPage, PageLabels, RenditionPage
from kimoko.modules.publication.api import RequestOptions, ScopeItem
from kimoko.modules.publication.domain.copy_files import PublicFile, PublicFileKind
from kimoko.modules.publication.domain.public_copy import PageCopy
from kimoko.modules.publication.events import PublicationReady
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.repositories import private_writes
from kimoko.modules.publication.publisher.service import (
    PublishError,
    PublishOutcome,
    PublishTools,
    publish_ready_request,
)
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.services.future_pages import check_future_pages
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    WHOLE,
    World,
    _block_item,
    world,
)

pytestmark = pytest.mark.docker

CANARY = "canari-e113b3-bloc-exclu"
PUBLISHED_TEXT = "texte publie du bloc garde"
OPTIONS = RequestOptions(public_title="Mouyondzi, mémoire du village", license="CC-BY-4.0")
PUB_TABLES = ("organization", "publication", "page", "block", "search_entry", "oai_record")


# --- Fakes ---------------------------------------------------------------------------------


@dataclass
class FakeBucket:
    objects: dict[str, bytes] = field(default_factory=dict)

    async def put(self, key: str, data: bytes, *, content_type: str) -> bool:
        if key in self.objects:
            return False
        self.objects[key] = data
        return True

    async def exists(self, key: str) -> bool:
        return key in self.objects

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    async def list_keys(self, prefix: str) -> list[str]:
        return sorted(key for key in self.objects if key.startswith(prefix))

    async def check(self) -> None:
        return None


@dataclass
class FakePurger:
    purged: list[UUID] = field(default_factory=list)

    async def purge(self, publication_id: UUID) -> bool:
        self.purged.append(publication_id)
        return True


class FakeMaker:
    """Deterministic files: a partial copy holds the kept blocks it was given, nothing else."""

    async def whole_page(
        self, page_id: UUID, archived_pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        return self._pdf(b"%PDF-whole " + archived_pdf, reused=True)

    async def partial_page(
        self, page_id: UUID, page: RenditionPage, labels: PageLabels, *, today: date
    ) -> tuple[PublicFile, ...]:
        assert page.excerpt  # « Extrait — blocs publiés »
        body = json.dumps([b.text_content for b in page.blocks], ensure_ascii=False)
        return self._pdf(b"%PDF-partial " + body.encode(), reused=False)

    async def image_block(
        self, page_id: UUID, block_id: UUID, image: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        return (
            PublicFile.of(
                PublicFileKind.LIGHT_COPY, b"webp" + image, "image/webp", block_id=block_id
            ),
        )

    async def pdf_block(
        self, page_id: UUID, block_id: UUID, pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        return (
            PublicFile.of(PublicFileKind.PUBLIC_COPY, pdf, "application/pdf", block_id=block_id),
        )

    def text_files(self, page_id: UUID, copy: PageCopy, *, today: date) -> tuple[PublicFile, ...]:
        return PublicCopyMaker.text_files(page_id, copy, today=today)

    @staticmethod
    def _pdf(data: bytes, *, reused: bool) -> tuple[PublicFile, ...]:
        return (
            PublicFile.of(
                PublicFileKind.PUBLIC_COPY,
                data,
                "application/pdf",
                page_count=1,
                reused_archival_file=reused,
            ),
            PublicFile.of(PublicFileKind.THUMBNAIL, b"RIFF-thumb" + data[-8:], "image/webp"),
        )


@dataclass
class FakeArchive:
    """What the seal verification answers: the files of each page, intact unless told otherwise."""

    files: dict[UUID, list[tuple[UUID, str, str, bytes]]]  # page -> (file, media, role, bytes)
    sealed: bool = True
    outcome: str = "ok"

    async def examine(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        inspect: Callable[[bytes], bytes],
    ) -> ExaminedPage[bytes] | None:
        return ExaminedPage(
            page_id,
            self.sealed,
            tuple(
                ExaminedFile(file_id, media, role, self.outcome, inspect(data))
                for file_id, media, role, data in self.files.get(page_id, [])
            ),
        )


async def _no_positions(
    uow: UnitOfWork, organization_id: UUID, page_ids: Sequence[UUID]
) -> Mapping[UUID, Mapping[str, object]]:
    return {}


# --- Fixtures and helpers ------------------------------------------------------------------


@dataclass
class Zone:
    zone: PublicZone
    bucket: FakeBucket
    purger: FakePurger
    pg: KimokoPostgres

    async def sql(self, sql: str, *args: object) -> list[Any]:
        conn = await asyncpg.connect(self.pg.dsn("app_owner", "kimoko_public"))
        try:
            return list(await conn.fetch(sql, *args))
        finally:
            await conn.close()

    async def dump(self) -> str:
        rows = []
        for table in PUB_TABLES:
            rows += [
                r[0] for r in await self.sql(f"SELECT row_to_json(t)::text FROM pub.{table} t")
            ]
        return "\n".join(sorted(rows))


@pytest.fixture
async def zone(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[Zone]:
    pg = kimoko_postgres_at_head
    engine = db.create_engine(
        f"postgresql://publisher_writer@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords["publisher_writer"]),
        application_name="kimoko-test",
        pool_size=2,
    )
    bucket, purger = FakeBucket(), FakePurger()
    public = PublicZone(
        engine=engine,
        sessions=db.session_factory(engine),
        bucket=bucket,  # type: ignore[arg-type]
        purger=purger,
    )
    try:
        yield Zone(public, bucket, purger, pg)
    finally:
        await engine.dispose()
        conn = await asyncpg.connect(pg.dsn("app_owner", "kimoko_public"))
        try:
            await conn.execute(
                "TRUNCATE pub.search_entry, pub.block, pub.page, pub.oai_record,"
                " pub.publication, pub.organization CASCADE"
            )
        finally:
            await conn.close()


async def _page(
    world: World,
    *blocks: dict[str, Any],
    sourced: Sequence[int] = (),
    audio: Sequence[int] = (),
    recognized: Mapping[int, str] | None = None,
) -> tuple[UUID, list[UUID]]:
    """An archived page of these blocks; `sourced`, `audio` and `recognized` are block indexes."""
    page, block_ids = await world.page(*blocks, archived=False)
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            for index in audio:
                file_id = new_id()
                await conn.execute(
                    "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
                    " media_type, size_bytes, sha256, encryption, scan_state) VALUES ($1, $2,"
                    " 'archive', $3, 'block_file', 'audio/mpeg', 3, repeat('a', 64), 'page_dek',"
                    " 'clean')",
                    file_id, ORG_B, f"{ORG_B}/audio-{file_id}",
                )  # fmt: skip
                await conn.execute(
                    "UPDATE app.block SET type = 'audio', text_content = NULL, text_plain = NULL,"
                    " file_id = $1 WHERE id = $2",
                    file_id, block_ids[index],
                )  # fmt: skip
            if sourced:
                code = await conn.fetchval("SELECT code FROM app.source_type ORDER BY code LIMIT 1")
                for index in sourced:
                    source = new_id()
                    await conn.execute(
                        "INSERT INTO app.source (id, organization_id, source_type_code,"
                        " reference_text, created_by) VALUES ($1, $2, $3, 'Archives', $4)",
                        source, ORG_B, code, world.people["sub-ben"],
                    )  # fmt: skip
                    await conn.execute(
                        "INSERT INTO app.block_source (block_id, source_id, organization_id)"
                        " VALUES ($1, $2, $3)",
                        block_ids[index], source, ORG_B,
                    )  # fmt: skip
            await world._archive(conn, page)
            for index, plain in (recognized or {}).items():
                await conn.execute(
                    "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine,"
                    " engine_version, plain_text) VALUES ($1, $2, $3, $4, 'native-text', '1',"
                    " $5)",
                    new_id(), ORG_B, page, block_ids[index], plain,
                )  # fmt: skip
    finally:
        await conn.close()
    return page, block_ids


async def _ready(
    world: World,
    scope: Sequence[ScopeItem] = (WHOLE,),
    *,
    passed: bool = True,
) -> tuple[UUID, UUID]:
    """A request forced to `ready`, with a finished campaign; (request, run)."""
    created = await world.service.create(
        world.policy(), world.document, scope=scope, options=OPTIONS
    )
    request_id, run_id = created.request.id, new_id()
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "UPDATE app.publication_request SET state = 'ready' WHERE id = $1", request_id
            )
            await conn.execute(
                "INSERT INTO app.publication_check_run (id, organization_id, request_id,"
                " finished_at, engine_version, overall_outcome)"
                " VALUES ($1, $2, $3, now(), '1.0.0', $4::text::app.check_outcome)",
                run_id, ORG_B, request_id, "passed" if passed else "uncertain",
            )  # fmt: skip
            policies = await conn.fetch(
                "SELECT id, code, version, severity::text FROM app.publication_policy"
                " WHERE organization_id IS NULL AND is_active"
            )
            for policy in policies:
                await conn.execute(
                    "INSERT INTO app.publication_check_result (id, organization_id, run_id,"
                    " policy_id, policy_code, policy_version, target_type, outcome, severity)"
                    " VALUES ($1, $2, $3, $4, $5, $6, 'request', 'passed',"
                    " $7::text::app.check_severity)",
                    new_id(), ORG_B, run_id, policy["id"], policy["code"], policy["version"],
                    policy["severity"],
                )  # fmt: skip
            if not passed:  # make sure a blocking rule is not a success (INV-11)
                await conn.execute(
                    "UPDATE app.publication_check_result r SET outcome = 'uncertain'"
                    " FROM app.publication_policy p WHERE r.run_id = $1 AND p.id = r.policy_id"
                    " AND p.severity = 'blocking'",
                    run_id,
                )
    finally:
        await conn.close()
    return request_id, run_id


async def _archive(world: World) -> FakeArchive:
    """Every file of the document's archived pages, with bytes that carry no content."""
    rows = await world.sql(
        "SELECT p.id AS page, f.id AS file, f.media_type, f.role::text AS role"
        " FROM app.page p JOIN app.file_object f ON f.id = p.archival_file_id"
        " WHERE p.document_id = $1"
        " UNION ALL SELECT b.page_id, f.id, f.media_type, f.role::text FROM app.block b"
        " JOIN app.page p ON p.id = b.page_id JOIN app.file_object f ON f.id = b.file_id"
        " WHERE p.document_id = $1",
        world.document,
    )
    files: dict[UUID, list[tuple[UUID, str, str, bytes]]] = {}
    for row in rows:
        data = f"archived-{row['file']}".encode()
        files.setdefault(row["page"], []).append(
            (row["file"], row["media_type"], row["role"], data)
        )
    return FakeArchive(files)


def _tools(archive: FakeArchive) -> PublishTools:
    return PublishTools(
        maker=FakeMaker(),
        archived=archive,
        word_positions=_no_positions,
        oai_domain="kimoko.test",
        portal_url="https://portail.kimoko.test",
    )


async def _publish(
    world: World, zone: Zone, request_id: UUID, run_id: UUID, archive: FakeArchive | None = None
) -> PublishOutcome | None:
    tools = _tools(archive or await _archive(world))
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        return await publish_ready_request(
            uow, zone.zone, tools, organization_id=ORG_B, request_id=request_id, run_id=run_id
        )


async def _refused(world: World, zone: Zone, request_id: UUID, run_id: UUID, **kw: Any) -> str:
    with pytest.raises(PublishError) as refused:
        await _publish(world, zone, request_id, run_id, **kw)
    return refused.value.code


async def _private_dump(world: World) -> str:
    rows = []
    for table in (
        "publication",
        "publication_page",
        "public_representation",
        "publication_history",
    ):
        rows += [r[0] for r in await world.sql(f"SELECT row_to_json(t)::text FROM app.{table} t")]
    return "\n".join(rows)


async def _state(world: World, request_id: UUID) -> str:
    rows = await world.sql(
        "SELECT state::text FROM app.publication_request WHERE id = $1", request_id
    )
    return str(rows[0][0])


# --- The whole path ------------------------------------------------------------------------


async def test_a_ready_request_is_published_in_the_bucket_pub_and_the_private_rows(
    world: World, zone: Zone
):
    partial, (_kept, excluded) = await _page(
        world, _text(PUBLISHED_TEXT), _text(CANARY), recognized={0: PUBLISHED_TEXT, 1: CANARY}
    )
    whole, _ = await _page(world, _text("page entiere"), recognized={0: "page entiere"})
    request_id, run_id = await _ready(world, (WHOLE, _block_item(excluded, excluded=True)))

    outcome = await _publish(world, zone, request_id, run_id)

    assert outcome is not None
    assert outcome.page_count == 2
    publication_id = outcome.publication_id
    # pub
    (publication,) = await zone.sql(
        "SELECT id, slug, title, license, public_page_count, is_active FROM pub.publication"
    )
    assert publication["id"] == publication_id
    assert publication["title"] == OPTIONS.public_title
    assert (publication["license"], publication["public_page_count"]) == ("CC-BY-4.0", 2)
    assert publication["is_active"]
    pages = await zone.sql(
        "SELECT id, number, is_partial, public_copy_key, public_sha256, citation, public_identifier"
        " FROM pub.page ORDER BY number"
    )
    assert [(p["number"], p["is_partial"]) for p in pages] == [(1, True), (2, False)]
    assert all(p["public_identifier"].startswith("org-b/") for p in pages)
    assert all(p["citation"].startswith(OPTIONS.public_title) for p in pages)
    assert len(await zone.sql("SELECT 1 FROM pub.block")) == 2  # the kept blocks only
    assert len(await zone.sql("SELECT 1 FROM pub.search_entry")) == 2
    (oai,) = await zone.sql("SELECT identifier, set_spec, is_deleted FROM pub.oai_record")
    assert oai["identifier"].startswith("oai:kimoko.test:org-b/")
    assert (oai["set_spec"], oai["is_deleted"]) == ("org-b", False)
    # bucket: every representation is there, under its key
    representations = await world.sql(
        "SELECT r.public_object_key, r.kind, r.block_id, r.sha256, pp.public_sha256,"
        " pp.is_full_page, pp.source_page_id, pp.id AS page_row"
        " FROM app.public_representation r JOIN app.publication_page pp"
        " ON pp.id = r.publication_page_id"
    )
    assert {r["public_object_key"] for r in representations} == set(zone.bucket.objects)
    assert all(
        r["public_object_key"].startswith(f"{ORG_B}/{publication_id}/") for r in representations
    )
    assert {r["page_row"] for r in representations} == {p["id"] for p in pages}
    by_source = {r["source_page_id"]: r for r in representations}
    assert by_source[partial]["is_full_page"] is False
    assert by_source[whole]["is_full_page"] is True
    copies = [r for r in representations if r["kind"] == "public_copy" and r["block_id"] is None]
    assert all(r["sha256"] == r["public_sha256"] for r in copies)
    # private rows, journal, outbox, state, purge
    (private,) = await world.sql(
        "SELECT id, state::text, public_slug, request_id FROM app.publication"
    )
    assert (private["id"], private["state"], private["request_id"]) == (
        publication_id,
        "published",
        request_id,
    )
    (history,) = await world.sql(
        "SELECT event, actor_id, details FROM app.publication_history WHERE publication_id = $1",
        publication_id,
    )
    assert (history["event"], history["actor_id"]) == ("PUBLISHED", None)
    assert set(json.loads(history["details"])) == {"page_count", "partial_page_count", "file_count"}
    (journal,) = await world.sql(
        "SELECT actor_system, actor_id, object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_PUBLISHED'"
    )
    assert (journal["actor_system"], journal["actor_id"]) == ("system:publisher", None)
    assert (journal["object_type"], journal["object_id"]) == ("publication", publication_id)
    assert set(json.loads(journal["details"])) == {
        "request_id",
        "run_id",
        "pages",
        "partial_pages",
        "files",
    }
    (event,) = await world.sql(
        "SELECT aggregate_id, payload FROM app.outbox_event"
        " WHERE event_type = 'PublicationPublished'"
    )
    assert event["aggregate_id"] == publication_id
    assert json.loads(event["payload"])["request_id"] == str(request_id)
    assert await _state(world, request_id) == "published"
    assert zone.purger.purged == [publication_id]


async def test_canary_an_excluded_block_is_nowhere_public_nor_in_the_rows_written(
    world: World, zone: Zone
):
    """INV-3, INV-9: its text and its recognised text stay private."""
    _, (_, excluded) = await _page(
        world, _text(PUBLISHED_TEXT), _text(CANARY), recognized={0: PUBLISHED_TEXT, 1: CANARY}
    )
    request_id, run_id = await _ready(world, (WHOLE, _block_item(excluded, excluded=True)))

    await _publish(world, zone, request_id, run_id)

    dump = await zone.dump()
    assert PUBLISHED_TEXT in dump  # the kept block is published
    assert CANARY not in dump
    assert str(excluded) not in dump  # nor the id of a private block
    assert all(CANARY.encode() not in data for data in zone.bucket.objects.values())
    assert any(PUBLISHED_TEXT.encode() in data for data in zone.bucket.objects.values())
    private = await _private_dump(world)
    assert CANARY not in private
    journal = await world.sql("SELECT details::text FROM app.audit_log")
    assert all(CANARY not in row[0] for row in journal)


async def test_inv8_a_block_without_source_is_unsourced_and_a_sourced_one_is_not(
    world: World, zone: Zone
):
    await _page(world, _text("avec source"), _text("sans source"), sourced=(0,))
    request_id, run_id = await _ready(world)

    await _publish(world, zone, request_id, run_id)

    rows = await zone.sql("SELECT position, is_unsourced FROM pub.block ORDER BY position")
    assert [(r["position"], r["is_unsourced"]) for r in rows] == [(1, False), (2, True)]


# --- Replay --------------------------------------------------------------------------------


async def test_a_replay_after_success_does_nothing(world: World, zone: Zone):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world)
    assert await _publish(world, zone, request_id, run_id) is not None
    before_pub, before_bucket = await zone.dump(), dict(zone.bucket.objects)

    assert await _publish(world, zone, request_id, run_id) is None

    assert await zone.dump() == before_pub
    assert zone.bucket.objects == before_bucket
    assert len(await world.sql("SELECT 1 FROM app.publication")) == 1
    assert len(await world.sql("SELECT 1 FROM app.publication_history")) == 1
    assert zone.purger.purged == [zone.purger.purged[0]]


async def test_a_replay_after_a_private_rollback_takes_the_pub_ids_again(
    world: World, zone: Zone, monkeypatch: pytest.MonkeyPatch
):
    """Decision 1: `pub` was written, the private transaction rolled back; the replay writes the
    same rows, never a second active publication."""
    await _page(world, _text("un"))
    await _page(world, _text("deux"))
    request_id, run_id = await _ready(world)
    real = private_writes.insert_publication

    async def failing(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("private transaction lost")

    monkeypatch.setattr(private_writes, "insert_publication", failing)
    with pytest.raises(RuntimeError):
        await _publish(world, zone, request_id, run_id)
    assert await _state(world, request_id) == "ready"
    assert not await world.sql("SELECT 1 FROM app.publication")
    (orphan,) = await zone.sql("SELECT id FROM pub.publication WHERE is_active")
    orphan_pages = {r["number"]: r["id"] for r in await zone.sql("SELECT number, id FROM pub.page")}
    keys = set(zone.bucket.objects)

    monkeypatch.setattr(private_writes, "insert_publication", real)
    outcome = await _publish(world, zone, request_id, run_id)

    assert outcome is not None
    assert outcome.publication_id == orphan["id"]
    rows = await world.sql("SELECT public_number, id FROM app.publication_page")
    assert {r["public_number"]: r["id"] for r in rows} == orphan_pages
    assert len(await zone.sql("SELECT 1 FROM pub.publication WHERE is_active")) == 1
    assert set(zone.bucket.objects) == keys  # content addressed: the same keys
    assert await _state(world, request_id) == "published"


# --- Pages archived during the campaign (INV-11; E11.7a, ADR 0078) -------------------------


async def test_inv11_a_page_archived_after_the_campaign_started_is_left_to_the_future_pages(
    world: World, zone: Zone
):
    """The campaign did not check it: the publisher leaves it out, then the future pages run
    its own campaign once the request is published."""
    first, _ = await _page(world, _text("un"))
    request_id, run_id = await _ready(world)
    late, _ = await _page(world, _text("archivee apres le debut de la campagne"))

    outcome = await _publish(world, zone, request_id, run_id)

    assert outcome is not None
    assert outcome.page_count == 1
    rows = await world.sql("SELECT source_page_id FROM app.publication_page")
    assert [r["source_page_id"] for r in rows] == [first]
    assert [r["number"] for r in await zone.sql("SELECT number FROM pub.page")] == [1]
    (publication,) = await zone.sql("SELECT public_page_count FROM pub.publication")
    assert publication["public_page_count"] == 1
    assert "archivee apres" not in await zone.dump()
    assert all(b"archivee apres" not in data for data in zone.bucket.objects.values())

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        followed = await check_future_pages(uow, ORG_B, world.document, examiner=None)

    assert [(o.request_id, o.page_id) for o in followed] == [(request_id, late)]
    runs = await world.sql(
        "SELECT page_id FROM app.publication_check_run WHERE page_id IS NOT NULL"
    )
    assert [r["page_id"] for r in runs] == [late]


# --- Slug guard (decision 7) ---------------------------------------------------------------


async def test_a_second_publication_of_the_same_document_is_refused_before_any_write(
    world: World, zone: Zone
):
    await _page(world, _text("un"))
    first, first_run = await _ready(world)
    await _publish(world, zone, first, first_run)
    before_pub, before_bucket = await zone.dump(), dict(zone.bucket.objects)
    second, second_run = await _ready(world)

    assert await _refused(world, zone, second, second_run) == "slug_taken"

    assert await zone.dump() == before_pub
    assert zone.bucket.objects == before_bucket
    assert await _state(world, second) == "ready"
    assert len(await world.sql("SELECT 1 FROM app.publication")) == 1


async def test_pub_ids_owned_by_another_request_are_not_taken(world: World, zone: Zone):
    """A private publication withdrawn but still active in `pub`: its ids belong to its request."""
    await _page(world, _text("un"))
    first, first_run = await _ready(world)
    await _publish(world, zone, first, first_run)
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute("UPDATE app.publication SET state = 'withdrawn', ended_at = now()")
    finally:
        await conn.close()
    before_pub = await zone.dump()
    second, second_run = await _ready(world)

    assert await _refused(world, zone, second, second_run) == "slug_taken"
    assert await zone.dump() == before_pub


# --- Nothing is published ------------------------------------------------------------------


async def test_a_request_no_longer_ready_is_left_alone(world: World, zone: Zone):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world)
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "UPDATE app.publication_request SET state = 'cancelled' WHERE id = $1", request_id
            )
    finally:
        await conn.close()

    assert await _publish(world, zone, request_id, run_id) is None
    assert await zone.dump() == ""
    assert not zone.bucket.objects


async def test_the_event_of_an_older_campaign_is_left_alone(world: World, zone: Zone):
    await _page(world, _text("un"))
    request_id, _ = await _ready(world)

    assert await _publish(world, zone, request_id, new_id()) is None
    assert await zone.dump() == ""
    assert await _state(world, request_id) == "ready"


async def test_inv11_a_campaign_that_is_not_ready_refuses(world: World, zone: Zone):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world, passed=False)

    assert await _refused(world, zone, request_id, run_id) == "checks_not_ready"
    assert await zone.dump() == ""
    assert not zone.bucket.objects


@pytest.mark.parametrize(("sealed", "outcome"), [(False, "ok"), (True, "mismatch")])
async def test_an_archived_file_not_intact_refuses(
    world: World, zone: Zone, sealed: bool, outcome: str
):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world)
    archive = await _archive(world)
    archive.sealed, archive.outcome = sealed, outcome

    code = await _refused(world, zone, request_id, run_id, archive=archive)

    assert code == "archived_files_not_intact"
    assert await zone.dump() == ""
    assert not zone.bucket.objects
    assert await _state(world, request_id) == "ready"


async def test_an_audio_block_is_not_publishable(world: World, zone: Zone):
    """ADR 0067: no public copy of a recording in phase 1."""
    await _page(world, _text("parole"), _text("son"), audio=(1,))
    request_id, run_id = await _ready(world)

    assert await _refused(world, zone, request_id, run_id) == "block_type_not_publishable"
    assert await zone.dump() == ""


# --- Handler -------------------------------------------------------------------------------


async def test_the_handler_refuses_to_run_outside_worker_publisher():
    received: Any = type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None),  # type: ignore[arg-type]
            "event": PublicationReady(request_id=new_id(), document_id=new_id(), run_id=new_id()),
        },
    )()
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handlers.generate_public_copy(None, received)  # type: ignore[arg-type]
