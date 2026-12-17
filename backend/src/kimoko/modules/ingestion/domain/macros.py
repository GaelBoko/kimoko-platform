"""Macros in an office file: where they live, what refuses an import (E7.2c; ADR 0048, 0049).

Pure. LibreOffice's own macro policy could not be shown to block anything (ADR 0048, "Limite
constatée"), so an office file that carries a macro is refused BEFORE it reaches LibreOffice: the
most restrictive reading (CLAUDE.md §4). The check looks for the places macros are stored, never
runs anything. It is a gate, not a proof: what it does not know (an Excel 4 macro sheet inside a
legacy `.xls`, say) is listed in the ADR.

- OOXML (`docx`, `xlsx`, `pptx`): a `vbaProject.bin` part, an Excel 4 `macrosheets/` part;
- ODF (`odt`, `ods`, `odp`): a `Basic/` or `Scripts/` directory, or a script event
  bound in an XML part (`script:event-listener`);
- legacy OLE (`doc`, `xls`, `ppt`): a `_VBA_PROJECT`, `VBA` or `Macros` entry in the directory of
  the compound file. Entries are looked for where a directory entry can be (128-byte slots whose
  name length field agrees), not anywhere in the bytes: text that merely says "Macros" is not
  refused.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

__all__ = [
    "MACRO_ERROR",
    "has_macro_part",
    "has_script_binding",
    "ole_has_macro_entry",
]

MACRO_ERROR: Final = "macros_present"

_OOXML_MARKERS: Final = ("vbaproject.bin", "/macrosheets/", "/vbadata.xml")
_ODF_DIRECTORIES: Final = ("basic/", "scripts/")
_OLE_MAGIC: Final = bytes.fromhex("d0cf11e0a1b11ae1")
_OLE_MACRO_NAMES: Final = ("_VBA_PROJECT", "_VBA_PROJECT_CUR", "VBA", "Macros")
_SLOT: Final = 128  # a directory entry of a compound file
_NAME_LENGTH_AT: Final = 64  # u16, bytes including the final NUL
_BINDING: Final = b"script:event-listener"


def has_macro_part(names: Iterable[str]) -> bool:
    """True if a part of a ZIP-based office file (OOXML or ODF) is a macro store."""
    for raw in names:
        name = "/" + raw.replace("\\", "/").lstrip("/").casefold()
        if any(marker in name for marker in _OOXML_MARKERS):
            return True
        relative = name.lstrip("/")
        if any(relative.startswith(directory) for directory in _ODF_DIRECTORIES):
            return True
    return False


def has_script_binding(chunk: bytes) -> bool:
    """True if an XML part of an ODF file binds an event to a script. Meant for the parts that
    hold events (`content.xml`, `styles.xml`, `settings.xml`), read in pieces overlapping by
    `len(binding) - 1` bytes by the caller."""
    return _BINDING in chunk


def binding_overlap() -> int:
    """How many bytes consecutive pieces must share so that no binding straddles two of them."""
    return len(_BINDING) - 1


def ole_has_macro_entry(data: bytes) -> bool:
    """True if the directory of a compound file lists a macro store."""
    if not data.startswith(_OLE_MAGIC):
        return False
    for name in _OLE_MACRO_NAMES:
        encoded = name.encode("utf-16-le")
        length = (len(name) + 1) * 2
        start = 0
        while (position := data.find(encoded, start)) != -1:
            start = position + 1
            if position % _SLOT != 0 or position + _SLOT > len(data):
                continue
            declared = int.from_bytes(
                data[position + _NAME_LENGTH_AT : position + _NAME_LENGTH_AT + 2], "little"
            )
            terminator = data[position + len(encoded) : position + len(encoded) + 2]
            if declared == length and terminator == b"\x00\x00":
                return True
    return False
