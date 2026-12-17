"""Seal manifest of a page (dossier-technique §6.6, DOMAIN_MODEL §5.6; R5, H-20; pure).

The manifest is the canonical JSON (RFC 8785) of what the seal covers; its SHA-256 is
`page.sealed_hash`. What is in it never changes; what is left out evolves or is derived: the status
and validation level of blocks, the recognised text (H-20), publications. The content of a text
block enters as the digest of its canonical form (`services/fingerprints.py`).

Beyond the reference example, the manifest also carries the caption of a block, the locator of each
source link and, for a consent, its block and the digest of its proof (ADR 0031, point 4): all of
it is sealed content, which a provable seal must cover. `import_original` stays `null` until the
import epic. Only the technical name of the software appears (CLAUDE.md §0.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final
from uuid import UUID

from kimoko.modules.archiving.domain.canonical import JsonValue

__all__ = [
    "MANIFEST_VERSION",
    "ManifestBlock",
    "ManifestConsent",
    "ManifestFile",
    "ManifestInput",
    "ManifestPage",
    "ManifestSource",
    "build_manifest",
]

MANIFEST_VERSION: Final = 1
SOFTWARE_NAME: Final = "kimoko"


@dataclass(frozen=True, slots=True)
class ManifestFile:
    sha256: str  # of the clear content (CLAUDE.md §10.3)
    media_type: str
    size_bytes: int  # of the clear content


@dataclass(frozen=True, slots=True)
class ManifestSource:
    source_id: UUID
    type: str
    reference: str
    locator: str | None


@dataclass(frozen=True, slots=True)
class ManifestBlock:
    position: int
    type: str
    language: str
    sensitivity: str
    caption: str | None
    content_sha256: str | None = None  # `text` blocks: see `fingerprints.text_content_sha256`
    file: ManifestFile | None = None  # `image`, `pdf` and `audio` blocks
    sources: tuple[ManifestSource, ...] = ()


@dataclass(frozen=True, slots=True)
class ManifestConsent:
    consent_id: UUID
    type: str
    scope: str
    block_position: int | None  # None: the consent covers the page
    proof_sha256: str | None


@dataclass(frozen=True, slots=True)
class ManifestPage:
    id: UUID
    number: int
    title: str
    date_start: date | None
    date_end: date | None
    date_precision: str
    author_label: str | None
    section_label: str | None
    corrects_page_number: int | None
    unsourced_accepted: bool


@dataclass(frozen=True, slots=True)
class ManifestInput:
    organization_id: UUID
    organization_slug: str
    document_id: UUID
    document_slug: str
    document_title: str
    page: ManifestPage
    blocks: tuple[ManifestBlock, ...]
    rendition: ManifestFile  # the PDF/A of the page
    pdfa_flavour: str  # `3b`
    verapdf_outcome: str  # `passed`: the preview exists only then (INV-11)
    consents: tuple[ManifestConsent, ...]
    sealed_at: datetime
    sealed_by_id: UUID
    sealed_by_name: str
    sealed_by_orcid: str | None
    software_version: str
    renderer: str  # e.g. `weasyprint-63.1`


def _day(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _file(file: ManifestFile) -> dict[str, JsonValue]:
    return {"sha256": file.sha256, "media_type": file.media_type, "size": file.size_bytes}


def _block(block: ManifestBlock) -> dict[str, JsonValue]:
    entry: dict[str, JsonValue] = {
        "position": block.position,
        "type": block.type,
        "language": block.language,
        "sensitivity": block.sensitivity,
        "caption": block.caption,
        "sources": [
            {
                "source_id": str(s.source_id),
                "type": s.type,
                "reference": s.reference,
                "locator": s.locator,
            }
            for s in sorted(block.sources, key=lambda s: str(s.source_id))
        ],
    }
    if block.content_sha256 is not None:
        entry["content_sha256"] = block.content_sha256
    elif block.file is not None:
        entry["file"] = _file(block.file)
    else:
        raise ValueError("a block carries a content digest (text) or a file")
    return entry


def _instant(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("the sealing instant is timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_manifest(data: ManifestInput) -> dict[str, JsonValue]:
    page = data.page
    if page.number < 1:
        raise ValueError("an archived page has a number")
    return {
        "manifest_version": MANIFEST_VERSION,
        "organization": {"id": str(data.organization_id), "slug": data.organization_slug},
        "document": {
            "id": str(data.document_id),
            "slug": data.document_slug,
            "title": data.document_title,
        },
        "page": {
            "id": str(page.id),
            "number": page.number,
            "title": page.title,
            "date": {
                "start": _day(page.date_start),
                "end": _day(page.date_end),
                "precision": page.date_precision,
            },
            "author_label": page.author_label,
            "section_label": page.section_label,
            "corrects_page_number": page.corrects_page_number,
            "unsourced_accepted": page.unsourced_accepted,
        },
        "blocks": [_block(b) for b in sorted(data.blocks, key=lambda b: b.position)],
        "archival_rendition": {
            **_file(data.rendition),
            "pdfa": data.pdfa_flavour,
            "verapdf": data.verapdf_outcome,
        },
        "import_original": None,
        "consents": [
            {
                "consent_id": str(c.consent_id),
                "type": c.type,
                "scope": c.scope,
                "block_position": c.block_position,
                "proof_sha256": c.proof_sha256,
            }
            for c in sorted(data.consents, key=lambda c: str(c.consent_id))
        ],
        "sealed_at": _instant(data.sealed_at),
        "sealed_by": {
            "id": str(data.sealed_by_id),
            "display_name": data.sealed_by_name,
            "orcid": data.sealed_by_orcid,
        },
        "software": {
            "name": SOFTWARE_NAME,
            "version": data.software_version,
            "renderer": data.renderer,
        },
    }
