"""What the checks on files read in the bytes of an archived file (E10.3c2, ADR 0063).

`inspect` looks at a file in memory and answers counts and kinds only, never a value of the file
(DB-17): its real type (magic bytes), the active content of a PDF (`security.formats`) and the
hidden metadata a public copy must not carry (`hidden_metadata.strip`). It changes nothing: the
archived file stays as it is (INV-1); removing the metadata is the publisher's work on the copy
(E11), which replays the rules on that copy.

The standard properties a producer sets (title, dates, software, the XMP of a PDF/A) are not
reported: what is reported is what can name a person or a place (author, camera, GPS, comments,
annotations, attachments).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Final, cast

import magic
from PIL import Image
from pypdf import PdfReader

__all__ = ["ALLOWED_MEDIA_TYPES", "Inspection", "inspect"]

ALLOWED_MEDIA_TYPES: Final = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/tiff",
        "image/webp",
        "application/pdf",
        "audio/wav",
        "audio/x-wav",
        "audio/flac",
        "audio/x-flac",
        "audio/mpeg",
        "audio/ogg",
        "audio/webm",
        "audio/mp4",
        "video/webm",  # libmagic answers it for an audio-only WebM
        "video/ogg",
    }
)
_EXIF_GPS: Final = 0x8825
_EXIF_ARTIST: Final = 315
_EXIF_MAKE_MODEL: Final = (271, 272)
_PDF_ACTIVE_ACTIONS: Final = {"/JavaScript": "javascript", "/Launch": "launch"}
_PDF_AUTHOR_KEYS: Final = ("/Author", "/Keywords", "/Subject")
_PDF_STANDARD_KEYS: Final = frozenset(
    {
        "/Title", "/Author", "/Subject", "/Keywords", "/Creator", "/Producer",
        "/CreationDate", "/ModDate", "/Trapped",
    }
)  # fmt: skip
_PDF_ROOT_ACTIVE: Final = {
    "/OpenAction": "open_action",
    "/AA": "additional_actions",
    "/AcroForm": "form",
}


@dataclass(frozen=True, slots=True)
class Inspection:
    media_type: str  # by the magic bytes
    readable: bool = True
    active_content: tuple[str, ...] = ()  # sorted kinds
    hidden_metadata: Mapping[str, int] = field(default_factory=dict)  # kind -> count
    inspectable: bool = True  # False: no tool reads the metadata of this kind of file (audio)


def inspect(data: bytes) -> Inspection:
    sniffed = magic.from_buffer(data, mime=True)
    if sniffed == "application/pdf":
        return _pdf(data)
    if sniffed.startswith("image/"):
        return _image(data, sniffed)
    return Inspection(sniffed, inspectable=False)


def _image(data: bytes, media_type: str) -> Inspection:
    try:
        with Image.open(BytesIO(data)) as image:
            hidden: dict[str, int] = {}
            exif = image.getexif()
            if exif:
                hidden["exif"] = len(exif)
                if _EXIF_GPS in exif:
                    hidden["gps"] = 1
                if _EXIF_ARTIST in exif:
                    hidden["author"] = 1
                if any(tag in exif for tag in _EXIF_MAKE_MODEL):
                    hidden["device"] = 1
            info: dict[Any, Any] = dict(image.info)
            if info.get("xmp") or info.get("XML:com.adobe.xmp"):
                hidden["xmp"] = 1
            if info.get("photoshop"):
                hidden["iptc"] = 1
            if info.get("comment"):
                hidden["comment"] = 1
            text = getattr(image, "text", None)
            if text:
                hidden["text_chunks"] = len(text)
    except Exception:
        return Inspection(media_type, readable=False)
    return Inspection(media_type, hidden_metadata=hidden)


def _action_kind(action: object) -> str | None:
    try:
        kind = str(cast(Any, action).get_object().get("/S", ""))
    except Exception:
        return None
    return _PDF_ACTIVE_ACTIONS.get(kind)


def _pdf(data: bytes) -> Inspection:
    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            return Inspection("application/pdf", readable=False)
        active: set[str] = set()
        hidden: dict[str, int] = {}
        root = cast(Any, reader.trailer["/Root"])
        for key, kind in _PDF_ROOT_ACTIVE.items():
            if key in root:
                active.add(kind)
        if "/XFA" in root.get("/AcroForm", {}):
            active.add("xfa")
        names = root.get("/Names", {})
        if "/JavaScript" in names:
            active.add("javascript")
        if "/EmbeddedFiles" in names:
            hidden["attachments"] = 1
        info = reader.metadata
        if info is not None:
            authored = sum(1 for key in _PDF_AUTHOR_KEYS if str(info.get(key) or "").strip())
            if authored:
                hidden["properties"] = authored
            custom = [key for key in info if key not in _PDF_STANDARD_KEYS]
            if custom:
                hidden["custom_properties"] = len(custom)
        xmp = reader.xmp_metadata
        if xmp is not None and any(str(name).strip() for name in (xmp.dc_creator or [])):
            hidden["xmp_author"] = 1
        comments = 0
        for page in reader.pages:
            if "/AA" in page:
                active.add("additional_actions")
            for annotation in page.get("/Annots", []) or []:
                found = annotation.get_object()
                action = _action_kind(found["/A"]) if "/A" in found else None
                if action is not None:
                    active.add(action)
                subtype = str(found.get("/Subtype", ""))
                if subtype not in ("/Link", "/Widget"):
                    comments += 1
                if subtype == "/RichMedia":
                    active.add("rich_media")
        if comments:
            hidden["annotations"] = comments
    except Exception:
        return Inspection("application/pdf", readable=False)
    return Inspection(
        "application/pdf", active_content=tuple(sorted(active)), hidden_metadata=hidden
    )
