"""Digests of what archiving seals: the draft (R5, token), a text block and the manifest (§6.6).

The domain builds the JSON values; this module turns them into canonical bytes (RFC 8785,
`core.hashing`) and hashes them with SHA-256.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from kimoko.core.hashing import JsonValue, canonical_json, sha256_hex
from kimoko.modules.archiving.domain.draft_hash import DraftContent, draft_document
from kimoko.modules.archiving.domain.manifest import ManifestInput, build_manifest

__all__ = [
    "SealedManifest",
    "draft_hash",
    "seal_manifest",
    "text_content_form",
    "text_content_sha256",
]


@dataclass(frozen=True, slots=True)
class SealedManifest:
    content: bytes
    sha256: str  # = page.sealed_hash


def draft_hash(content: DraftContent) -> str:
    return sha256_hex(canonical_json(draft_document(content)))


def text_content_form(text_plain: str | None, text_content: Mapping[str, object] | None) -> bytes:
    """The sealed form of a text block: its plain text in NFC and its ProseMirror document,
    canonical (H-20: the recognised text is not part of it)."""
    form: JsonValue = {
        "plain": unicodedata.normalize("NFC", text_plain or ""),
        "doc": cast("JsonValue", text_content),
    }
    return canonical_json(form)


def text_content_sha256(text_plain: str | None, text_content: Mapping[str, object] | None) -> str:
    return sha256_hex(text_content_form(text_plain, text_content))


def seal_manifest(data: ManifestInput) -> SealedManifest:
    content = canonical_json(build_manifest(data))
    return SealedManifest(content, sha256_hex(content))
