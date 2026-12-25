"""`public_api.citation` (E11.4b): the four formats of a stable citation."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from kimoko.public_api.citation import CitedPage, cite

PAGE = CitedPage(
    citation="Mouyondzi, page 12, archivée le 23/11/2026",
    public_identifier="labo-histoire/mouyondzi/p/12",
    permalink="https://portail.example/p/labo-histoire/mouyondzi/12",
    publication_title="Mouyondzi — mémoire du village",
    page_title="Le marché {de} 1958 & 50 %",
    organization="Laboratoire d'histoire",
    number=12,
    date_start=date(1958, 6, 30),
    date_precision="month",
    archived_at=datetime(2026, 11, 23, 10, 14, tzinfo=UTC),
    language="fr",
)


def test_text_is_the_recorded_citation_and_the_permalink():
    assert cite(PAGE, "text") == f"{PAGE.citation}. {PAGE.permalink}\n"


def test_ris_has_one_field_per_line_ending_with_crlf():
    ris = cite(PAGE, "ris")
    lines = ris.split("\r\n")
    assert lines[0] == "TY  - GEN"
    assert f"TI  - {PAGE.page_title}" in lines
    assert f"ID  - {PAGE.public_identifier}" in lines
    assert f"UR  - {PAGE.permalink}" in lines
    assert "PY  - 1958" in lines
    assert "DA  - 1958/06" in lines
    assert lines[-2] == "ER  - "
    assert "\n" not in ris.replace("\r\n", "")


def test_bibtex_escapes_special_characters_and_keys_the_identifier():
    bib = cite(PAGE, "bibtex")
    assert bib.startswith("@misc{labo_histoire_mouyondzi_p_12,\n")
    assert "title = {Le marché \\{de\\} 1958 \\& 50 \\%}" in bib
    assert "year = {1958}" in bib
    assert f"\\url{{{PAGE.permalink}}}" in bib


def test_csl_json_is_a_list_with_date_parts_by_precision():
    (item,) = json.loads(cite(PAGE, "csl-json"))
    assert item["id"] == PAGE.public_identifier
    assert item["URL"] == PAGE.permalink
    assert item["issued"] == {"date-parts": [[1958, 6]]}
    assert item["container-title"] == PAGE.publication_title


@pytest.mark.parametrize(
    ("precision", "parts"),
    [("day", [1958, 6, 30]), ("year", [1958]), ("decade", [1958]), ("undated", None)],
)
def test_the_issued_date_follows_the_precision(precision, parts):
    (item,) = json.loads(cite(replace(PAGE, date_precision=precision), "csl-json"))
    assert item.get("issued") == (None if parts is None else {"date-parts": [parts]})


def test_a_page_without_title_is_named_after_its_publication_and_number():
    (item,) = json.loads(cite(replace(PAGE, page_title=None), "csl-json"))
    assert item["title"] == "Mouyondzi — mémoire du village, page 12"


def test_line_breaks_never_split_a_ris_field():
    ris = cite(replace(PAGE, page_title="Ligne 1\nTY  - FAKE"), "ris")
    assert "\r\nTY  - FAKE" not in ris
