"""Keys of the bucket `public` (ARCHITECTURE.md §13.2, adapted to the public zone; ADR 0071).

`{organization_id}/{publication_id}/{publication_page_id}/{kind}/{sha256}.{ext}`: addressed by
content (a key is a hash, an object is never overwritten) and made of public identifiers only,
never the id of a private page or block (DATABASE_DESIGN.md §16).
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from kimoko.modules.publication.domain.copy_files import PublicFile

__all__ = ["EXTENSIONS", "public_object_key"]

# `PublicFile.media_type` -> extension; a file of another type is never sent to the bucket.
EXTENSIONS: Final = {
    "application/pdf": "pdf",
    "image/webp": "webp",
    "text/plain; charset=utf-8": "txt",
    "application/json": "json",
}


def public_object_key(
    organization_id: UUID, publication_id: UUID, publication_page_id: UUID, file: PublicFile
) -> str:
    extension = EXTENSIONS.get(file.media_type)
    if extension is None:
        raise ValueError("no public extension for this media type")
    return (
        f"{organization_id}/{publication_id}/{publication_page_id}"
        f"/{file.kind.value}/{file.sha256}.{extension}"
    )
