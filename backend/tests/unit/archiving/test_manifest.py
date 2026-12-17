"""Seal manifest (dossier-technique §6.6; R5, H-20): content, canonical form, what is left out."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from kimoko.core.hashing import canonical_json, sha256_hex
from kimoko.modules.archiving.domain.manifest import (
    ManifestBlock,
    ManifestConsent,
    ManifestFile,
    ManifestInput,
    ManifestPage,
    ManifestSource,
)
from kimoko.modules.archiving.services.fingerprints import seal_manifest, text_content_sha256

DIGEST = "a" * 64


def _id(n: int) -> UUID:
    return UUID(int=n)


TEXT = ManifestBlock(
    position=1,
    type="text",
    language="fr",
    sensitivity="none",
    caption=None,
    content_sha256=text_content_sha256("Le marché", {"type": "doc", "content": []}),
    sources=(ManifestSource(_id(9), "oral_source", "Entretien, 2025", "00:12"),),
)
IMAGE = ManifestBlock(
    position=2,
    type="image",
    language="fr",
    sensitivity="none",
    caption="Vue du marché",
    file=ManifestFile("b" * 64, "image/tiff", 48_211_331),
)
BASE = ManifestInput(
    organization_id=_id(1),
    organization_slug="labo",
    document_id=_id(2),
    document_slug="mouyondzi",
    document_title="Mouyondzi",
    page=ManifestPage(
        id=_id(3),
        number=12,
        title="Le marché de 1958",
        date_start=date(1958, 1, 1),
        date_end=date(1958, 12, 31),
        date_precision="year",
        author_label="Collecte communautaire",
        section_label=None,
        corrects_page_number=None,
        unsourced_accepted=False,
    ),
    blocks=(IMAGE, TEXT),
    rendition=ManifestFile("c" * 64, "application/pdf", 1234),
    pdfa_flavour="3b",
    verapdf_outcome="passed",
    consents=(ManifestConsent(_id(7), "image_rights", "archive_and_publish", 2, DIGEST),),
    sealed_at=datetime(2026, 11, 23, 10, 14, 3, 512345, tzinfo=UTC),
    sealed_by_id=_id(5),
    sealed_by_name="Ada",
    sealed_by_orcid=None,
    software_version="0.1.0",
    renderer="weasyprint-63.1",
)


def test_manifest_is_canonical_json_whose_digest_is_the_sealed_hash():
    sealed = seal_manifest(BASE)
    document = json.loads(sealed.content)
    assert document["manifest_version"] == 1
    assert document["sealed_at"] == "2026-11-23T10:14:03.512345Z"
    assert document["software"] == {
        "name": "kimoko",
        "version": "0.1.0",
        "renderer": "weasyprint-63.1",
    }
    assert sealed.content == canonical_json(document)  # RFC 8785: sorted keys, no spacing
    assert sealed.sha256 == sha256_hex(sealed.content)
    assert seal_manifest(BASE) == sealed  # deterministic
    assert len(sealed.sha256) == 64


def test_blocks_are_in_position_order_whatever_the_input_order():
    document = json.loads(seal_manifest(BASE).content)
    assert [b["position"] for b in document["blocks"]] == [1, 2]
    assert seal_manifest(replace(BASE, blocks=(TEXT, IMAGE))) == seal_manifest(BASE)


def test_text_block_carries_a_digest_and_a_file_block_its_file():
    first, second = json.loads(seal_manifest(BASE).content)["blocks"]
    assert first["content_sha256"] == TEXT.content_sha256
    assert "file" not in first
    assert second["file"] == {"sha256": "b" * 64, "media_type": "image/tiff", "size": 48_211_331}
    assert "content_sha256" not in second


def test_status_validation_and_recognised_text_are_not_in_the_manifest():
    # H-20 and DOMAIN_MODEL §5.6: what evolves or is derived stays out.
    text = seal_manifest(BASE).content.decode()
    for name in ("status", "validation_level", "ocr", "recognised", "brand", "Kimoko"):
        assert name not in text


def test_every_sealed_field_changes_the_hash():
    page = BASE.page
    changes = [
        replace(BASE, document_title="Autre"),
        replace(BASE, page=replace(page, number=13)),
        replace(BASE, page=replace(page, title="Autre")),
        replace(BASE, page=replace(page, date_precision="decade")),
        replace(BASE, page=replace(page, author_label="Autre")),
        replace(BASE, page=replace(page, section_label="I")),
        replace(BASE, page=replace(page, corrects_page_number=3)),
        replace(BASE, page=replace(page, unsourced_accepted=True)),
        replace(BASE, blocks=(replace(IMAGE, caption="Autre"), TEXT)),
        replace(BASE, blocks=(replace(IMAGE, language="en"), TEXT)),
        replace(BASE, blocks=(replace(IMAGE, sensitivity="personal"), TEXT)),
        replace(BASE, blocks=(IMAGE, replace(TEXT, sources=()))),
        replace(BASE, blocks=(IMAGE, replace(TEXT, content_sha256=DIGEST))),
        replace(BASE, rendition=ManifestFile("d" * 64, "application/pdf", 1234)),
        replace(BASE, consents=()),
        replace(BASE, sealed_at=BASE.sealed_at.replace(microsecond=1)),
        replace(BASE, sealed_by_name="Bob"),
        replace(BASE, renderer="weasyprint-64"),
    ]
    hashes = {seal_manifest(c).sha256 for c in changes}
    assert len(hashes) == len(changes)
    assert seal_manifest(BASE).sha256 not in hashes


def test_the_sealing_instant_is_timezone_aware():
    with pytest.raises(ValueError, match="timezone"):
        seal_manifest(replace(BASE, sealed_at=datetime(2026, 1, 1)))  # noqa: DTZ001


def test_an_archived_page_has_a_number_and_a_block_has_content():
    with pytest.raises(ValueError, match="number"):
        seal_manifest(replace(BASE, page=replace(BASE.page, number=0)))
    with pytest.raises(ValueError, match="digest"):
        seal_manifest(replace(BASE, blocks=(replace(IMAGE, file=None),)))


def test_text_digest_is_nfc_and_covers_the_document_but_not_the_key_order():
    composed, decomposed = "é", "é"
    assert text_content_sha256(composed, None) == text_content_sha256(decomposed, None)
    one = text_content_sha256("a", {"type": "doc", "x": 1})
    assert one == text_content_sha256("a", {"x": 1, "type": "doc"})
    assert one != text_content_sha256("a", {"type": "doc", "x": 2})
    assert one != text_content_sha256("b", {"type": "doc", "x": 1})
