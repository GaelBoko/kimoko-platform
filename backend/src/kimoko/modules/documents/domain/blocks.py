"""Rules of a block of a page in construction (DOMAIN_MODEL.md §5.5, §8.3, H-16; pure: no I/O).

A `text` block holds a rich text and no file; `image`, `pdf` and `audio` blocks hold a file of the
matching real type and no rich text. A request to archive a sacred content only makes sense on a
`sacred` block (INV-12 forbids its publication in any case).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.modules.documents.domain.richtext import valid_string

__all__ = [
    "MAX_BLOCKS",
    "MAX_CAPTION",
    "NewBlock",
    "check_content_shape",
    "media_type_matches",
    "validate_metadata",
]

BLOCK_TYPES: Final = frozenset({"text", "image", "pdf", "audio"})
SENSITIVITIES: Final = frozenset(
    {"none", "personal_data", "identifiable_person", "community_knowledge", "restricted", "sacred"}
)
MAX_BLOCKS: Final = 200  # per page
MAX_CAPTION: Final = 2000
_LANGUAGE: Final = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")  # BCP 47, H-16


@dataclass(frozen=True, slots=True)
class NewBlock:
    type: str
    text_content: object | None = None
    file_id: UUID | None = None
    caption: str | None = None
    language: str | None = None  # default: the language of the document
    sensitivity: str = "none"
    sacred_archive_requested: bool = False


def _invalid(field: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, "INVALID", "invalid")]
    )


def check_content_shape(block_type: str, *, has_text: bool, has_file: bool) -> None:
    if block_type not in BLOCK_TYPES:
        raise _invalid("type")
    if has_text != (block_type == "text"):
        raise _invalid("text_content")
    if has_file != (block_type != "text"):
        raise _invalid("file_id")


def validate_metadata(
    *, caption: str | None, language: str | None, sensitivity: str, sacred_requested: bool
) -> None:
    if caption is not None and (len(caption) > MAX_CAPTION or not valid_string(caption)):
        raise _invalid("caption")
    if language is not None and not _LANGUAGE.fullmatch(language):
        raise _invalid("language")
    if sensitivity not in SENSITIVITIES:
        raise _invalid("sensitivity")
    if sacred_requested and sensitivity != "sacred":
        raise _invalid("sacred_archive_requested")


def media_type_matches(block_type: str, media_type: str) -> bool:
    if block_type == "pdf":
        return media_type == "application/pdf"
    return block_type in ("image", "audio") and media_type.startswith(f"{block_type}/")
