"""Keys of the bucket `public` (E11.3a, ADR 0071): public ids, content addressing, known types."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.modules.publication.domain.copy_files import PublicFile, PublicFileKind
from kimoko.modules.publication.publisher.keys import EXTENSIONS, public_object_key

ORG = UUID("0193a1b2-0000-7000-8000-0000000000a1")
PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b1")
PUBLICATION_PAGE = UUID("0193a1b2-0000-7000-8000-0000000000c1")
PRIVATE_BLOCK = UUID("0193a1b2-0000-7000-8000-0000000000d1")


@pytest.mark.parametrize(
    ("kind", "media_type", "extension"),
    [
        (PublicFileKind.PUBLIC_COPY, "application/pdf", "pdf"),
        (PublicFileKind.THUMBNAIL, "image/webp", "webp"),
        (PublicFileKind.LIGHT_COPY, "image/webp", "webp"),
        (PublicFileKind.PUBLIC_TEXT, "text/plain; charset=utf-8", "txt"),
        (PublicFileKind.WORD_POSITIONS, "application/json", "json"),
    ],
)
def test_the_key_is_made_of_public_ids_the_kind_and_the_hash(
    kind: PublicFileKind, media_type: str, extension: str
):
    file = PublicFile.of(kind, b"contenu", media_type)
    key = public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, file)
    assert key == f"{ORG}/{PUBLICATION}/{PUBLICATION_PAGE}/{kind.value}/{file.sha256}.{extension}"


def test_the_block_of_a_file_never_enters_its_key():
    file = PublicFile.of(PublicFileKind.THUMBNAIL, b"image", "image/webp", block_id=PRIVATE_BLOCK)
    assert str(PRIVATE_BLOCK) not in public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, file)


def test_the_same_content_gives_the_same_key_another_content_another():
    one = PublicFile.of(PublicFileKind.PUBLIC_TEXT, b"a", "text/plain; charset=utf-8")
    same = PublicFile.of(PublicFileKind.PUBLIC_TEXT, b"a", "text/plain; charset=utf-8")
    other = PublicFile.of(PublicFileKind.PUBLIC_TEXT, b"b", "text/plain; charset=utf-8")
    key = public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, one)
    assert key == public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, same)
    assert key != public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, other)


@pytest.mark.parametrize("media_type", ["audio/ogg", "image/png", "text/plain", "text/html"])
def test_an_unknown_media_type_is_refused(media_type: str):
    file = PublicFile.of(PublicFileKind.PUBLIC_COPY, b"x", media_type)
    with pytest.raises(ValueError, match="no public extension"):
        public_object_key(ORG, PUBLICATION, PUBLICATION_PAGE, file)


def test_the_extensions_cover_the_types_the_copy_maker_produces():
    assert set(EXTENSIONS) == {
        "application/pdf",
        "image/webp",
        "text/plain; charset=utf-8",
        "application/json",
    }
