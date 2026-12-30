"""Self-contained export of a document as a BagIt 1.0 package (RFC 8493; E13.4a, ADR 0093; pure).

The domain lays out the package and writes its tag files; the task (E13.4b) streams the payload
bytes, whose digests it gives here, then checks the whole package with `verify_export.py`, which
travels in it. Layout, relative to the bag root:

    bagit.txt  bag-info.txt  manifest-sha256.txt  tagmanifest-sha256.txt
    index.json  dc.xml  premis.xml  verify_export.py
    data/pages/<number>/manifest.json        the sealed manifest: SHA-256 = `sealed_hash`
    data/pages/<number>/rendition.pdf        the PDF/A of the page
    data/pages/<number>/blocks/<position>.*  a block file, or the canonical form of a text block
    data/pages/<number>/consents/<id>.*      a consent proof (C4: the seal covers its digest)

A withdrawn page, shredded or not, is a tombstone in `index.json` (number, `sealed_hash`, dates,
public notice) and nothing under `data/` (C3, H-02). Neither the recognised text nor the
derivatives enter (C5, H-20: they are not sealed). Only the technical name of the software appears.
"""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

__all__ = [
    "EXPORT_VERSION",
    "ExportDocument",
    "ExportFile",
    "ExportIntegrityError",
    "ExportPage",
    "ExportTombstone",
    "build_tag_files",
    "page_dir",
    "payload_layout",
]

EXPORT_VERSION: Final = 1
SOFTWARE_NAME: Final = "kimoko"
_ROLES: Final = frozenset({"manifest", "archival_rendition", "block_file", "block_text",
                           "consent_proof"})  # fmt: skip
_EXTENSIONS: Final = {
    "application/pdf": ".pdf", "application/json": ".json", "image/jpeg": ".jpg",
    "image/png": ".png", "image/tiff": ".tif", "image/webp": ".webp", "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/flac": ".flac", "audio/mp4": ".m4a",
}  # fmt: skip
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
_KEY: Final = re.compile(r"^[0-9A-Za-z-]{1,64}$")
_DC: Final = "http://purl.org/dc/elements/1.1/"
_OAI_DC: Final = "http://www.openarchives.org/OAI/2.0/oai_dc/"
_PREMIS: Final = "http://www.loc.gov/premis/v3"
_XSI: Final = "http://www.w3.org/2001/XMLSchema-instance"


class ExportIntegrityError(ValueError):
    """What is about to be exported does not match its seal (EXPORT_INTEGRITY_FAILED, INV-11)."""


@dataclass(frozen=True, slots=True)
class ExportFile:
    role: str  # `manifest`, `archival_rendition`, `block_file`, `block_text`, `consent_proof`
    key: str  # block position or consent id; empty for the manifest and the rendition
    media_type: str
    sha256: str  # of the clear content (CLAUDE.md §10.3)
    size_bytes: int


@dataclass(frozen=True, slots=True)
class ExportPage:
    number: int
    sealed_hash: str
    sealed_at: datetime
    files: tuple[ExportFile, ...]


@dataclass(frozen=True, slots=True)
class ExportTombstone:
    number: int
    sealed_hash: str
    sealed_at: datetime
    withdrawn_at: datetime
    public_notice: str
    crypto_shredded: bool


@dataclass(frozen=True, slots=True)
class ExportDocument:
    export_id: UUID
    organization_id: UUID
    organization_slug: str
    organization_name: str
    document_id: UUID
    document_slug: str
    document_title: str
    document_state: str  # C1: `archived` or `sealed`, said in the index
    document_sealed_at: datetime | None
    creator_name: str  # C10: display name of the author, the export is private
    languages: tuple[str, ...]
    pages: tuple[ExportPage, ...]
    tombstones: tuple[ExportTombstone, ...]
    exported_at: datetime
    software_version: str


def page_dir(number: int) -> str:
    return f"data/pages/{number:04d}"


def _path(number: int, file: ExportFile) -> str:
    if file.role not in _ROLES or not _SHA256.fullmatch(file.sha256) or file.size_bytes < 0:
        raise ValueError(f"invalid export file of page {number}")
    if file.role == "manifest":
        return f"{page_dir(number)}/manifest.json"
    if file.role == "archival_rendition":
        return f"{page_dir(number)}/rendition.pdf"
    if not _KEY.fullmatch(file.key):
        raise ValueError(f"invalid export file key of page {number}")
    folder = "consents" if file.role == "consent_proof" else "blocks"
    key = f"{int(file.key):02d}" if folder == "blocks" else file.key
    return f"{page_dir(number)}/{folder}/{key}{_EXTENSIONS.get(file.media_type, '.bin')}"


def _instant(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("an export instant is timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def payload_layout(document: ExportDocument) -> dict[str, ExportFile]:
    """Every payload file by its path in the bag (the task writes the bytes there)."""
    numbers = [p.number for p in document.pages] + [t.number for t in document.tombstones]
    if not document.pages or len(set(numbers)) != len(numbers) or min(numbers) < 1:
        raise ValueError("an export holds archived pages, each number once")
    if any("\n" in v or "\r" in v for v in (document.organization_name, document.creator_name)):
        raise ValueError("a bag-info value is one line")
    payload: dict[str, ExportFile] = {}
    for page in document.pages:
        manifests = [f for f in page.files if f.role == "manifest"]
        if len(manifests) != 1 or manifests[0].sha256 != page.sealed_hash:
            raise ExportIntegrityError(f"page {page.number}: manifest does not match its seal")
        for file in page.files:
            path = _path(page.number, file)
            if path in payload:
                raise ValueError(f"page {page.number}: {path} given twice")
            payload[path] = file
    return payload


def _index(document: ExportDocument, payload: Mapping[str, ExportFile]) -> bytes:
    pages: list[dict[str, object]] = []
    for page in document.pages:
        files = [
            {"path": path, "role": f.role, "media_type": f.media_type, "sha256": f.sha256,
             "size": f.size_bytes}
            for path, f in sorted(payload.items())
            if path.startswith(page_dir(page.number) + "/")
        ]  # fmt: skip
        pages.append({"number": page.number, "state": "archived", "sealed_hash": page.sealed_hash,
                      "sealed_at": _instant(page.sealed_at), "files": files})  # fmt: skip
    for t in document.tombstones:
        tombstone = {
            "number": t.number,
            "state": "withdrawn",
            "sealed_hash": t.sealed_hash,
            "sealed_at": _instant(t.sealed_at),
            "withdrawn_at": _instant(t.withdrawn_at),
            "public_notice": t.public_notice,
            "crypto_shredded": t.crypto_shredded,
        }
        pages.append(tombstone)  # C3: no file, no content
    index = {
        "export_version": EXPORT_VERSION,
        "export_id": str(document.export_id),
        "exported_at": _instant(document.exported_at),
        "software": {"name": SOFTWARE_NAME, "version": document.software_version},
        "organization": {"id": str(document.organization_id), "slug": document.organization_slug},
        "document": {
            "id": str(document.document_id),
            "slug": document.document_slug,
            "title": document.document_title,
            "state": document.document_state,
            "sealed_at": None
            if document.document_sealed_at is None
            else _instant(document.document_sealed_at),
        },
        "pages": sorted(pages, key=lambda p: int(str(p["number"]))),
    }
    return (json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def _xml(root: ET.Element) -> bytes:
    ET.indent(root)
    data: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data + b"\n"


def _dublin_core(document: ExportDocument) -> bytes:
    ET.register_namespace("oai_dc", _OAI_DC)
    ET.register_namespace("dc", _DC)
    root = ET.Element(f"{{{_OAI_DC}}}dc")
    date = document.document_sealed_at or max(p.sealed_at for p in document.pages)
    for name, value in (
        ("title", document.document_title),
        ("creator", document.creator_name),
        ("publisher", document.organization_name),
        ("identifier", f"{document.organization_slug}/{document.document_slug}"),
        ("date", _instant(date)[:10]),
        ("type", "Text"),
        ("format", "application/pdf"),
        *(("language", language) for language in document.languages),
    ):
        ET.SubElement(root, f"{{{_DC}}}{name}").text = value
    return _xml(root)


def _premis(document: ExportDocument, payload: Mapping[str, ExportFile]) -> bytes:
    ET.register_namespace("premis", _PREMIS)
    ET.register_namespace("xsi", _XSI)
    root = ET.Element(f"{{{_PREMIS}}}premis", {"version": "3.0"})

    def sub(parent: ET.Element, name: str, text: str | None = None) -> ET.Element:
        element = ET.SubElement(parent, f"{{{_PREMIS}}}{name}")
        element.text = text
        return element

    def identifier(parent: ET.Element, kind: str, value: str) -> None:
        element = sub(parent, f"{kind}Identifier")
        sub(element, f"{kind}IdentifierType", "local")
        sub(element, f"{kind}IdentifierValue", value)

    for path, file in sorted(payload.items()):
        obj = sub(root, "object")
        obj.set(f"{{{_XSI}}}type", "premis:file")
        identifier(obj, "object", path)
        characteristics = sub(obj, "objectCharacteristics")
        fixity = sub(characteristics, "fixity")
        sub(fixity, "messageDigestAlgorithm", "SHA-256")
        sub(fixity, "messageDigest", file.sha256)
        sub(characteristics, "size", str(file.size_bytes))
        sub(sub(sub(characteristics, "format"), "formatDesignation"), "formatName", file.media_type)
    events = [
        (f"seal-{p.number}", "ingestion", p.sealed_at, f"page {p.number} sealed {p.sealed_hash}")
        for p in document.pages
    ]
    for t in document.tombstones:
        events.append((f"seal-{t.number}", "ingestion", t.sealed_at,
                       f"page {t.number} sealed {t.sealed_hash}"))  # fmt: skip
        events.append((f"withdrawal-{t.number}", "deaccession", t.withdrawn_at,
                       f"page {t.number} withdrawn"))  # fmt: skip
    events.append((f"export-{document.export_id}", "dissemination", document.exported_at,
                   f"document {document.document_id} exported"))  # fmt: skip
    agent_id = f"{SOFTWARE_NAME}-{document.software_version}"
    for event_id, event_type, at, detail in events:
        event = sub(root, "event")
        identifier(event, "event", event_id)
        sub(event, "eventType", event_type)
        sub(event, "eventDateTime", _instant(at))
        sub(sub(event, "eventDetailInformation"), "eventDetail", detail)
        sub(sub(event, "eventOutcomeInformation"), "eventOutcome", "success")
        identifier(event, "linkingAgent", agent_id)
    agent = sub(root, "agent")
    identifier(agent, "agent", agent_id)
    sub(agent, "agentName", f"{SOFTWARE_NAME} {document.software_version}")
    sub(agent, "agentType", "software")
    return _xml(root)


def _manifest(entries: Mapping[str, str]) -> bytes:
    return "".join(f"{digest}  {path}\n" for path, digest in sorted(entries.items())).encode()


def build_tag_files(document: ExportDocument, verifier: bytes) -> dict[str, bytes]:
    """Every file of the package outside `data/`, by path; `verifier` is `verify_export.py`."""
    payload = payload_layout(document)
    oxum = f"{sum(f.size_bytes for f in payload.values())}.{len(payload)}"
    tags: dict[str, bytes] = {
        "bagit.txt": b"BagIt-Version: 1.0\nTag-File-Character-Encoding: UTF-8\n",
        "bag-info.txt": (
            f"Source-Organization: {document.organization_name}\n"
            f"External-Identifier: {document.organization_slug}/{document.document_slug}\n"
            f"Internal-Sender-Identifier: {document.document_id}\n"
            f"Bagging-Date: {_instant(document.exported_at)[:10]}\n"
            f"Bag-Software-Agent: {SOFTWARE_NAME} {document.software_version}\n"
            f"Payload-Oxum: {oxum}\n"
        ).encode(),
        "manifest-sha256.txt": _manifest({p: f.sha256 for p, f in payload.items()}),
        "index.json": _index(document, payload),
        "dc.xml": _dublin_core(document),
        "premis.xml": _premis(document, payload),
        "verify_export.py": verifier,
    }
    tags["tagmanifest-sha256.txt"] = _manifest(
        {p: hashlib.sha256(b).hexdigest() for p, b in tags.items()}
    )
    return tags
