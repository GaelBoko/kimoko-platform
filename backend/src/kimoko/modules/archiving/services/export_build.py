"""Build the package of an export (E13.4b, ADR 0093; INV-1, INV-4, INV-11), run by a worker.

1. The right of the requester is checked again (INV-4), then the archived pages are listed; a
   withdrawn page is a tombstone, none of its files is read.
2. The sealed manifest of each page says what is exported. Every file is decrypted as a stream,
   hashed again and compared with it while the ZIP is encrypted straight into `working`: nothing in
   clear on a disk, a few MiB in memory.
3. The stored package is read back and checked by `verify_export.py`, the script it carries.
4. The document is locked and its pages listed again: a page withdrawn meanwhile makes the job
   start again. A withdrawal takes the same lock, so it comes before (seen here) or after (it then
   finds a `ready` export to revoke, E13.4b2).

A difference is a `failed` export, never `ready` (INV-11). A store or key service that does not
answer raises: the job is retried.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import zipfile
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any, Final, cast
from uuid import UUID

import structlog

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import KimokoError
from kimoko.core.hashing import sha256_hex
from kimoko.core.security.access import PolicyRegistry
from kimoko.modules.archiving.domain.export_limits import ExportLimits
from kimoko.modules.archiving.domain.export_package import (
    ExportDocument,
    ExportFile,
    ExportIntegrityError,
    ExportPage,
    ExportTombstone,
    build_tag_files,
    payload_layout,
)
from kimoko.modules.archiving.export_tools import verify_export
from kimoko.modules.archiving.repositories import exports, seal, withdrawals
from kimoko.modules.archiving.services.exports import exportable_document, requester_policy
from kimoko.modules.archiving.services.fingerprints import text_content_form
from kimoko.modules.documents.api import (
    PublishableDocument,
    read_scope_catalog,
    read_sealed_content,
)
from kimoko.modules.identity.api import display_names, organization_brief, organization_settings
from kimoko.modules.provenance.api import consents
from kimoko.modules.storage.api import (
    Bucket,
    EncryptedReader,
    EnvelopeError,
    FileRecord,
    FileRole,
    FileService,
    KeyProvider,
    ObjectNotFoundError,
    ObjectStore,
    OrganizationKeys,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    file_records,
    object_context,
    plaintext_size,
)

__all__ = ["ExportBuilder", "PagesChangedError", "package_key", "zip_stream"]

INTEGRITY_FAILED: Final = "EXPORT_INTEGRITY_FAILED"
TOO_LARGE: Final = "EXPORT_TOO_LARGE"
NOT_ALLOWED: Final = "FORBIDDEN_ACTION"  # the requester lost the right since the request

_log = structlog.get_logger(__name__)

type _Open = Callable[[], AsyncIterator[bytes]]


def package_key(organization_id: UUID, document_id: UUID, export_id: UUID) -> str:
    """Named by the export: its digest is known once written. A retry writes it again."""
    return f"{organization_id}/{document_id}/{export_id}/{FileRole.EXPORT_PACKAGE.value}.zip"


class _RefusedError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class PagesChangedError(Exception):
    """A page was withdrawn or archived during the build: the job is retried."""


class _Sink:
    """Where `zipfile` writes: no `seek` nor `tell`, so it streams (data descriptors)."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def write(self, data: bytes) -> int:
        self._buffer += data
        return len(data)

    def flush(self) -> None: ...

    def drain(self) -> bytes:
        data = bytes(self._buffer)
        self._buffer.clear()
        return data


def _held(data: bytes) -> _Open:
    async def chunks() -> AsyncIterator[bytes]:
        yield data

    return chunks


async def zip_stream(
    entries: list[tuple[str, ExportFile, _Open]], tags: dict[str, bytes], at: datetime
) -> AsyncIterator[bytes]:
    """The ZIP of the package. Each payload file is compared with the digest and size expected."""
    sink = _Sink()
    date = at.timetuple()[:6]
    files = [(path, file.sha256, file.size_bytes, read) for path, file, read in entries]
    for path, data in sorted(tags.items()):
        files.append((path, sha256_hex(data), len(data), _held(data)))
    with zipfile.ZipFile(cast("Any", sink), "w", zipfile.ZIP_DEFLATED, compresslevel=1) as bag:
        for path, sha256, size, read in files:
            info = zipfile.ZipInfo(path, date)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.file_size = size  # ZIP64 when it is needed
            digest, seen = hashlib.sha256(), 0
            with bag.open(info, "w") as entry:
                async for chunk in read():
                    digest.update(chunk)
                    seen += len(chunk)
                    if seen > size:
                        raise ExportIntegrityError(f"{path}: longer than sealed")
                    entry.write(chunk)
                    yield sink.drain()
            if digest.hexdigest() != sha256 or seen != size:
                raise ExportIntegrityError(f"{path}: differs from what was sealed")
    yield sink.drain()


class _Package(io.BufferedReader):
    """The stored package, for `verify_export.verify`: a file that is not a folder."""

    def is_dir(self) -> bool:
        return False


@dataclass(frozen=True, slots=True)
class _Gathered:
    pages: tuple[ExportPage, ...]
    tombstones: tuple[ExportTombstone, ...]
    languages: tuple[str, ...]
    readers: dict[tuple[int, str, str], _Open]  # by page number, role and key


class ExportBuilder:
    def __init__(
        self,
        store: ObjectStore,
        provider: KeyProvider,
        registry: PolicyRegistry,
        *,
        software_version: str,
    ) -> None:
        self._store, self._provider, self._registry = store, provider, registry
        self._keys = OrganizationKeys(provider)
        self._files = FileService(store)
        self._audit = AuditLog()
        self._version = software_version

    async def build(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        export_id: UUID,
        *,
        second_factor: bool,
    ) -> None:
        row = await exports.read(uow.session, organization_id, export_id, lock=True)
        if row is None or row.state != "requested":  # done already
            return
        await exports.mark_building(uow.session, organization_id, export_id)
        key = package_key(organization_id, row.document_id, export_id)
        try:
            await self._build(uow, organization_id, row, key, second_factor=second_factor)
        except _RefusedError as error:
            code = error.code
        except (ExportIntegrityError, EnvelopeError, ObjectNotFoundError):
            code = INTEGRITY_FAILED
        else:
            return
        await self._store.delete(Bucket.WORKING, key)
        await exports.mark_failed(
            uow.session, organization_id, export_id, code=code, at=clock.now()
        )
        await self._audit.append(
            uow,
            actor,
            AuditOperation.EXPORT_FAILED,
            "document_export",
            export_id,
            {"document_id": str(row.document_id), "error_code": code},
        )
        _log.warning("export_failed", export_id=str(export_id), error_code=code)

    async def _build(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        row: exports.ExportRow,
        key: str,
        *,
        second_factor: bool,
    ) -> None:
        async def allowed(*, lock: bool = False) -> PublishableDocument:
            policy = await requester_policy(
                uow, organization_id, row.requested_by, self._registry, second_factor=second_factor
            )
            if policy is None:
                raise _RefusedError(NOT_ALLOWED)
            try:
                return await exportable_document(uow, policy, row.document_id, lock=lock)
            except KimokoError:
                raise _RefusedError(NOT_ALLOWED) from None

        source = await allowed()
        limits = ExportLimits.from_settings(await organization_settings(uow, organization_id))
        states = await self._states(uow, organization_id, row.document_id)
        found = await self._gather(uow, organization_id, states)
        document = await self._describe(uow, row.id, source, found)
        layout = sorted(payload_layout(document).items())
        if sum(file.size_bytes for _, file in layout) > limits.max_bytes:
            raise _RefusedError(TOO_LARGE)
        verifier = resources.files(verify_export.__package__ or "").joinpath("verify_export.py")
        tags = build_tag_files(document, verifier.read_bytes())
        entries = [
            (path, file, found.readers[(int(path.split("/")[2]), file.role, file.key)])
            for path, file in layout
        ]

        dek = await self._keys.dek(uow, organization_id)
        digest, size = hashlib.sha256(), 0

        async def package() -> AsyncIterator[bytes]:
            nonlocal size
            async for chunk in zip_stream(entries, tags, document.exported_at):
                digest.update(chunk)
                size += len(chunk)
                yield chunk

        await self._store.put_stream(
            Bucket.WORKING,
            key,
            encrypt_stream(dek, package(), context=object_context(Bucket.WORKING, key)),
            content_type="application/zip",
            overwrite=True,
        )
        await self._verify(dek, key, size)

        await allowed(lock=True)
        if await self._states(uow, organization_id, row.document_id) != states:
            raise PagesChangedError
        file = await self._files.record(
            uow,
            organization_id,
            bucket=Bucket.WORKING,
            key=key,
            role=FileRole.EXPORT_PACKAGE,
            media_type="application/zip",
            size_bytes=encrypted_size(size),
            sha256=digest.hexdigest(),
            encryption="org_dek",
            created_by=row.requested_by,
        )
        at = clock.now()
        await exports.mark_ready(
            uow.session,
            organization_id,
            row.id,
            file_id=file.id,
            sha256=file.sha256,
            size_bytes=size,
            at=at,
            expires_at=at + limits.ttl,
        )

    async def _verify(self, dek: bytes, key: str, size: int) -> None:
        loop = asyncio.get_running_loop()
        reader = EncryptedReader(self._store, dek, Bucket.WORKING, key, size, loop)
        package = cast("Path", _Package(reader))  # `verify` only asks for `is_dir` and reads
        try:
            problems = await asyncio.to_thread(verify_export.verify, package)
        except (KeyError, ValueError, TypeError, zipfile.BadZipFile) as error:
            raise ExportIntegrityError("the package is unreadable") from error
        if problems:  # their text names digests and paths only, but is not needed
            raise ExportIntegrityError(f"{len(problems)} problem(s) in the package")
        _log.info("export_verified", size=size)

    async def _states(
        self, uow: UnitOfWork, organization_id: UUID, document_id: UUID
    ) -> list[tuple[int, UUID, str]]:
        """(number, id, state) of the numbered pages: a draft has no number and never leaves."""
        catalog = await read_scope_catalog(uow, organization_id, document_id)
        return [
            (page.number, page.id, page.state)
            for page in catalog.pages
            if page.number is not None and page.state in ("archived", "withdrawn")
        ]

    async def _describe(
        self, uow: UnitOfWork, export_id: UUID, source: PublishableDocument, found: _Gathered
    ) -> ExportDocument:
        organization = await organization_brief(uow, source.organization_id)
        author = source.target.author_id
        names = await display_names(uow, source.organization_id, [author])
        assert organization is not None  # the organisation of the transaction

        def line(value: str) -> str:
            return " ".join(value.split())  # a bag-info value is one line

        return ExportDocument(
            export_id=export_id,
            organization_id=source.organization_id,
            organization_slug=organization.slug,
            organization_name=line(organization.name),
            document_id=source.id,
            document_slug=source.slug,
            document_title=source.title,
            document_state=source.state,
            document_sealed_at=source.sealed_at,
            creator_name=line(names.get(author, "")),
            languages=found.languages,
            pages=found.pages,
            tombstones=found.tombstones,
            exported_at=clock.now(),
            software_version=self._version,
        )

    async def _gather(
        self, uow: UnitOfWork, organization_id: UUID, states: list[tuple[int, UUID, str]]
    ) -> _Gathered:
        pages: list[ExportPage] = []
        tombstones: list[ExportTombstone] = []
        languages: set[str] = set()
        readers: dict[tuple[int, str, str], _Open] = {}
        for number, page_id, state in states:
            record = await seal.read_page_seal(uow.session, organization_id, page_id)
            if record is None:
                raise ExportIntegrityError(f"page {number}: no seal")
            if state == "withdrawn":
                tombstones.append(
                    await self._tombstone(uow, organization_id, number, page_id, record)
                )
                continue
            files = await self._page_files(uow, organization_id, page_id, record, languages)
            for file, read in files:
                readers[(number, file.role, file.key)] = read
            sealed = tuple(file for file, _ in files)
            pages.append(ExportPage(number, record.manifest_sha256, record.sealed_at, sealed))
        if not pages:  # the last one was withdrawn since the request
            raise _RefusedError("NO_ARCHIVED_PAGE")
        return _Gathered(tuple(pages), tuple(tombstones), tuple(sorted(languages)), readers)

    async def _tombstone(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        number: int,
        page_id: UUID,
        record: seal.SealRecord,
    ) -> ExportTombstone:
        withdrawal = await withdrawals.executed_of_page(uow.session, organization_id, page_id)
        if withdrawal is None or withdrawal.executed_at is None:
            raise ExportIntegrityError(f"page {number}: withdrawn without a withdrawal")
        return ExportTombstone(
            number,
            record.manifest_sha256,
            record.sealed_at,
            withdrawal.executed_at,
            withdrawal.public_notice,
            withdrawal.crypto_shred,
        )

    async def _page_files(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        record: seal.SealRecord,
        languages: set[str],
    ) -> list[tuple[ExportFile, _Open]]:
        """Every file the sealed manifest of the page names, the manifest first."""
        content = await read_sealed_content(uow, organization_id, page_id)
        wrapped = await seal.read_page_key(uow.session, organization_id, page_id)
        if content is None:
            raise PagesChangedError  # withdrawn since the pages were listed
        if wrapped is None or content.sealed_hash != record.manifest_sha256:
            raise ExportIntegrityError("the page has no key or another seal")
        page_key = await self._provider.unwrap(organization_id, wrapped[1], wrapped[0])
        org_key = await self._keys.dek(uow, organization_id)

        def reader(file: FileRecord) -> _Open:
            key = page_key if file.encryption == "page_dek" else org_key
            return lambda: decrypt_stream(
                key,
                self._store.get_stream(file.bucket, file.object_key),
                context=object_context(file.bucket, file.object_key),
            )

        blocks = {block.position: block for block in content.blocks}
        ids = [record.manifest_file_id, content.archival_file_id]
        ids += [block.file_id for block in content.blocks if block.file_id is not None]
        records = await file_records(uow, organization_id, ids)
        read_manifest = reader(records[record.manifest_file_id])
        sealed = b"".join([chunk async for chunk in read_manifest()])
        if sha256_hex(sealed) != record.manifest_sha256:
            raise ExportIntegrityError("the stored manifest is not the sealed one")
        manifest: dict[str, Any] = json.loads(sealed)  # Any: the JSON of the manifest (§6.6)

        def named(role: str, key: str, entry: dict[str, Any]) -> ExportFile:
            return ExportFile(role, key, entry["media_type"], entry["sha256"], entry["size"])

        found: list[tuple[ExportFile, _Open]] = [
            (
                ExportFile("manifest", "", "application/json", record.manifest_sha256, len(sealed)),
                _held(sealed),
            ),
            (
                named("archival_rendition", "", manifest["archival_rendition"]),
                reader(records[content.archival_file_id]),
            ),
        ]
        for entry in manifest["blocks"]:
            if entry.get("language"):
                languages.add(entry["language"])
            block, key = blocks.get(entry["position"]), str(entry["position"])
            if block is None:
                raise ExportIntegrityError("a sealed block is missing")
            if "file" in entry:
                if block.file_id is None:
                    raise ExportIntegrityError("a sealed block has no file")
                file = named("block_file", key, entry["file"])
                found.append((file, reader(records[block.file_id])))
                continue
            form = text_content_form(block.text_plain, block.text_content)
            text = ExportFile(
                "block_text", key, "application/json", entry["content_sha256"], len(form)
            )
            found.append((text, _held(form)))
        for entry in manifest["consents"]:
            if entry["proof_sha256"] is None:
                continue
            consent = await consents.get(uow.session, organization_id, UUID(entry["consent_id"]))
            if consent is None or consent.proof_file_id is None:
                raise ExportIntegrityError("a sealed proof of consent is missing")
            proof = await self._files.get(uow, organization_id, consent.proof_file_id)
            file = ExportFile(
                "consent_proof",
                str(consent.id),
                proof.media_type,
                entry["proof_sha256"],
                plaintext_size(proof.size_bytes),
            )
            found.append((file, reader(proof)))
        return found
