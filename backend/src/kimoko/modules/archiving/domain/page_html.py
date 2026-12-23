"""HTML template of the archivable representation (pure; everything dynamic is escaped).

No brand element enters a sealed content (CLAUDE.md §0.3): the page shows its title, its date, its
author and its blocks, nothing else. Images are referenced as `kimoko-block:<position>`: the
renderer resolves that scheme from memory and refuses any other resource (SECURITY_MODEL.md §13).
"""

from __future__ import annotations

import re
from datetime import date
from html import escape
from typing import Final

from babel import Locale, UnknownLocaleError
from babel.dates import format_date, format_skeleton

from kimoko.modules.archiving.domain import richtext_html
from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    RenditionBlock,
    RenditionError,
    RenditionPage,
)

__all__ = ["RESOURCE_SCHEME", "build_html", "date_label", "resource_url"]

RESOURCE_SCHEME: Final = "kimoko-block"
_LANGUAGE: Final = re.compile(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8}){0,4}")
_DEFAULT_LANGUAGE: Final = "fr"
_DASH: Final = "2013"

# PDF/A forbids image interpolation, which WeasyPrint requests unless told otherwise.
_STYLE: Final = """
@page { size: A4; margin: 2cm }
body { font-family: 'Noto Serif', 'Noto Sans', serif; font-size: 11pt; line-height: 1.45 }
h1 { font-size: 20pt; margin: 0 0 0.2cm }
.meta { margin: 0 0 0.8cm; color: #333 }
.block { margin: 0 0 0.6cm }
img { max-width: 100%; max-height: 20cm; image-rendering: crisp-edges }
figcaption, .caption { font-size: 9.5pt; color: #333 }
.file { border: 0.5pt solid #555; padding: 0.3cm; font-size: 10pt }
.file dt { font-weight: bold } .file dd { margin: 0 0 0.15cm; word-break: break-all }
blockquote { margin-left: 0.8cm; border-left: 1pt solid #888; padding-left: 0.4cm }
pre, code { font-family: 'Noto Sans Mono', monospace; font-size: 9.5pt }
pre { white-space: pre-wrap }
.url { font-size: 9pt; word-break: break-all }
"""


def resource_url(position: int) -> str:
    return f"{RESOURCE_SCHEME}:{position}"


def _language(tag: str) -> str:
    return tag if _LANGUAGE.fullmatch(tag) else _DEFAULT_LANGUAGE


def _locale(language: str) -> Locale:
    try:
        return Locale.parse(language.replace("-", "_"))
    except (UnknownLocaleError, ValueError):
        return Locale.parse(_DEFAULT_LANGUAGE)


def _one(value: date, precision: str, locale: Locale) -> str:
    if precision == "year":
        return str(value.year)
    if precision == "month":
        return format_skeleton("yMMMM", value, locale=locale)
    if precision == "decade":
        start = value.year - value.year % 10
        return f"{start}{_DASH}{start + 9}"
    return format_date(value, format="long", locale=locale)


def date_label(page: RenditionPage, labels: PageLabels) -> str:
    """The date as the author gave it, with the precision the author chose."""
    if page.date_precision == "undated" or page.date_start is None:
        return labels.undated
    locale = _locale(page.language)
    first = _one(page.date_start, page.date_precision, locale)
    end = page.date_end
    if end is None or end == page.date_start or page.date_precision == "decade":
        return first
    return f"{first} {_DASH} {_one(end, page.date_precision, locale)}"


def _caption(block: RenditionBlock) -> str:
    return escape(block.caption) if block.caption else ""


def _file_block(block: RenditionBlock, labels: PageLabels) -> str:
    file = block.file
    if file is None:
        raise RenditionError("block_file_missing")
    heading = {"pdf": labels.pdf_attached, "audio": labels.audio_file}[block.type]
    caption = f'<p class="caption">{_caption(block)}</p>' if block.caption else ""
    return (
        f'<div class="file"><strong>{escape(heading)}</strong>{caption}<dl>'
        f"<dt>{escape(labels.media_type)}</dt><dd>{escape(file.media_type)}</dd>"
        f"<dt>{escape(labels.size)}</dt><dd>{file.size_bytes}</dd>"
        f"<dt>{escape(labels.sha256)}</dt><dd>{escape(file.sha256)}</dd></dl></div>"
    )


def _block(block: RenditionBlock, labels: PageLabels) -> str:
    language = escape(_language(block.language), quote=True)
    if block.type == "text":
        if block.text_content is None:
            raise RenditionError("block_text_missing")
        inner = richtext_html.to_html(block.text_content)
    elif block.type == "image":
        if block.file is None:
            raise RenditionError("block_file_missing")
        caption = f"<figcaption>{_caption(block)}</figcaption>" if block.caption else ""
        inner = (
            f'<figure><img src="{resource_url(block.position)}" alt="{_caption(block)}">'
            f"{caption}</figure>"
        )
    elif block.type in {"pdf", "audio"}:
        inner = _file_block(block, labels)
    else:
        raise RenditionError("block_type_unknown")
    return f'<div class="block" lang="{language}">{inner}</div>'


def _excerpt(page: RenditionPage) -> str:
    """The mention of a partial public copy; empty for an archived page (ADR 0070)."""
    return f'<p class="meta"><strong>{escape(page.excerpt)}</strong></p>' if page.excerpt else ""


def build_html(page: RenditionPage, labels: PageLabels) -> str:
    if not page.blocks:
        raise RenditionError("page_without_block")
    meta = [date_label(page, labels)]
    if page.author_label:
        meta.append(page.author_label)
    if page.section_label:
        meta.append(page.section_label)
    language = escape(_language(page.language), quote=True)
    return (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        f"<title>{escape(page.title)}</title><style>{_STYLE}</style></head><body>"
        f"<h1>{escape(page.title)}</h1>"
        f'<p class="meta">{" · ".join(escape(part) for part in meta)}</p>'
        f"{_excerpt(page)}"
        f"{''.join(_block(block, labels) for block in page.blocks)}</body></html>"
    )
