"""Stable citation of a public page in four formats (API_SPECIFICATION.md §10.1; E11.4b).

Built from what `pub` holds only: the recorded citation text (the same as in the private space,
H-18), the public identifier, the titles, the organisation and the page dates. Pure: no I/O.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Literal

__all__ = ["CITATION_MEDIA_TYPES", "CitedPage", "Format", "cite"]

type Format = Literal["text", "ris", "bibtex", "csl-json"]

CITATION_MEDIA_TYPES: Final[dict[str, str]] = {
    "text": "text/plain; charset=utf-8",
    "ris": "application/x-research-info-systems; charset=utf-8",
    "bibtex": "application/x-bibtex; charset=utf-8",
    "csl-json": "application/vnd.citationstyles.csl+json",
}
_BIBTEX_SPECIAL: Final = re.compile(r"([\\{}%&$#_^~])")
_KEY_CHARS: Final = re.compile(r"[^A-Za-z0-9]+")
_LINE_BREAKS: Final = re.compile(r"[\r\n]+")


@dataclass(frozen=True, slots=True)
class CitedPage:
    citation: str
    public_identifier: str
    permalink: str
    publication_title: str
    page_title: str | None
    organization: str
    number: int
    date_start: date | None
    date_precision: str | None
    archived_at: datetime
    language: str | None


def _line(value: str) -> str:
    return _LINE_BREAKS.sub(" ", value).strip()


def _title(page: CitedPage) -> str:
    return page.page_title or f"{page.publication_title}, page {page.number}"


def _date_parts(page: CitedPage) -> list[int] | None:
    if page.date_start is None or page.date_precision in (None, "undated"):
        return None
    start = page.date_start
    if page.date_precision == "day":
        return [start.year, start.month, start.day]
    if page.date_precision == "month":
        return [start.year, start.month]
    return [start.year]  # year, decade: the first year only


def _ris(page: CitedPage) -> str:
    lines = [
        "TY  - GEN",
        f"TI  - {_line(_title(page))}",
        f"T2  - {_line(page.publication_title)}",
        f"PB  - {_line(page.organization)}",
        f"ID  - {page.public_identifier}",
        f"UR  - {page.permalink}",
        f"N1  - {_line(page.citation)}",
    ]
    parts = _date_parts(page)
    if parts is not None:
        lines.append(f"PY  - {parts[0]}")
        lines.append("DA  - " + "/".join(f"{p:02d}" if i else str(p) for i, p in enumerate(parts)))
    if page.language:
        lines.append(f"LA  - {page.language}")
    lines.append("ER  - ")
    return "\r\n".join(lines) + "\r\n"  # RIS lines end with CR LF


def _bib(value: str) -> str:
    return _BIBTEX_SPECIAL.sub(r"\\\1", _line(value))


def _bibtex(page: CitedPage) -> str:
    key = _KEY_CHARS.sub("_", page.public_identifier).strip("_")
    fields = [
        f"  title = {{{_bib(_title(page))}}}",
        f"  organization = {{{_bib(page.organization)}}}",
        f"  howpublished = {{\\url{{{page.permalink}}}}}",
        f"  note = {{{_bib(page.citation)}}}",
    ]
    parts = _date_parts(page)
    if parts is not None:
        fields.append(f"  year = {{{parts[0]}}}")
    if page.language:
        fields.append(f"  language = {{{_bib(page.language)}}}")
    return "@misc{" + key + ",\n" + ",\n".join(fields) + "\n}\n"


def _csl(page: CitedPage) -> str:
    item: dict[str, object] = {
        "id": page.public_identifier,
        "type": "document",
        "title": _title(page),
        "container-title": page.publication_title,
        "publisher": page.organization,
        "URL": page.permalink,
        "note": page.citation,
    }
    parts = _date_parts(page)
    if parts is not None:
        item["issued"] = {"date-parts": [parts]}
    if page.language:
        item["language"] = page.language
    return json.dumps([item], ensure_ascii=False, sort_keys=True)


def cite(page: CitedPage, fmt: Format) -> str:
    if fmt == "text":
        return f"{_line(page.citation)}. {page.permalink}\n"
    if fmt == "ris":
        return _ris(page)
    if fmt == "bibtex":
        return _bibtex(page)
    return _csl(page)
