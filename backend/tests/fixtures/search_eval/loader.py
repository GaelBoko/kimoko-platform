"""Reads the corpus and the queries of the search evaluation set (E9.4, ADR 0056)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

__all__ = ["EvalDocument", "EvalPage", "EvalQuery", "load_corpus", "load_queries"]

_HERE = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class EvalPage:
    key: str  # `<document>-<page>`, stable: the set never depends on a generated identifier
    title: str
    text: str
    archived: bool


@dataclass(frozen=True, slots=True)
class EvalDocument:
    key: str
    title: str
    pages: tuple[EvalPage, ...]


@dataclass(frozen=True, slots=True)
class EvalQuery:
    id: str
    category: str
    text: str
    state: str  # `archived` or `draft`
    expect: str | None  # key of the page that must come first-ish, None when nothing is expected

    @property
    def known_limit(self) -> bool:
        return self.category == "limite_connue"

    @property
    def unanswerable(self) -> bool:
        return self.category == "sans_reponse"


def _read(name: str) -> dict[str, Any]:
    with (_HERE / name).open(encoding="utf-8") as handle:
        return cast("dict[str, Any]", yaml.safe_load(handle))


def load_corpus() -> tuple[EvalDocument, ...]:
    documents = []
    for raw in _read("corpus.yaml")["documents"]:
        pages = tuple(
            EvalPage(
                key=f"{raw['key']}-{page['key']}",
                title=page["title"],
                text=page["text"],
                archived=bool(page.get("archived", False)),
            )
            for page in raw["pages"]
        )
        documents.append(EvalDocument(raw["key"], raw["title"], pages))
    return tuple(documents)


def load_queries() -> tuple[EvalQuery, ...]:
    return tuple(
        EvalQuery(
            id=raw["id"],
            category=raw["category"],
            text=raw["q"],
            state=raw.get("state", "archived"),
            expect=raw.get("expect"),
        )
        for raw in _read("queries.yaml")["queries"]
    )
