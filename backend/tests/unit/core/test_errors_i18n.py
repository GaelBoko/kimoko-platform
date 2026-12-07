from __future__ import annotations

import re
from pathlib import Path

import pytest

from kimoko.core import correlation, i18n
from kimoko.core.errors import (
    ErrorCode,
    FieldError,
    KimokoError,
    NotFoundError,
    http_status,
    to_problem,
    translate_database_error,
)

API_SPEC = Path(__file__).resolve().parents[4] / "docs" / "API_SPECIFICATION.md"


def _documented_codes() -> dict[str, int]:
    """Codes of API_SPECIFICATION.md §13 with their HTTP status."""
    text = API_SPEC.read_text(encoding="utf-8")
    section = text.split("## 13. Table des codes d'erreur", 1)[1].split("\n## ", 1)[0]
    return {
        m.group(1): int(m.group(2))
        for m in re.finditer(r"^\| `([A-Z_]+)` \| (\d{3}) \|", section, re.MULTILINE)
    }


def test_error_codes_match_the_specification():
    documented = _documented_codes()
    assert len(documented) > 50
    assert {c.value: http_status(c) for c in ErrorCode} == documented


@pytest.mark.parametrize("locale", i18n.SUPPORTED_LOCALES)
def test_every_code_has_a_title(locale: str):
    keys = i18n.catalogue_keys(locale)
    missing = [c.value for c in ErrorCode if f"errors.{c.value}.title" not in keys]
    assert missing == []


def test_catalogues_have_the_same_keys():
    assert i18n.catalogue_keys("fr") == i18n.catalogue_keys("en")


def test_problem_body():
    token = correlation.bind_request_id("req_test_0001")
    try:
        problem = to_problem(
            KimokoError(ErrorCode.PAGE_SEALED, extensions={"server_version": "v1"}),
            instance="/api/v1/pages/x",
        )
    finally:
        correlation.reset_request_id(token)
    assert problem == {
        "type": "/problems/page-sealed",
        "title": "La page est archivée et ne peut plus être modifiée",
        "status": 409,
        "code": "PAGE_SEALED",
        "detail": None,
        "instance": "/api/v1/pages/x",
        "request_id": "req_test_0001",
        "errors": [],
        "server_version": "v1",
    }


def test_problem_in_english_and_field_errors():
    error = KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("title", "REQUIRED", "…")]
    )
    problem = to_problem(error, locale="en")
    assert problem["title"] == "Some fields are invalid"
    assert problem["errors"] == [{"field": "title", "code": "REQUIRED", "message": "…"}]


def test_extension_cannot_overwrite_standard_field():
    with pytest.raises(ValueError, match="code"):
        to_problem(KimokoError(ErrorCode.NOT_FOUND, extensions={"code": "OTHER"}))


def test_not_found_is_uniform():
    assert to_problem(NotFoundError()) == to_problem(KimokoError(ErrorCode.NOT_FOUND))


@pytest.mark.parametrize(
    ("message", "code", "known"),
    [
        ("page_sealed", ErrorCode.PAGE_SEALED, True),
        ("document_sealed", ErrorCode.DOCUMENT_SEALED, True),
        ("scope_not_archived", ErrorCode.SCOPE_NOT_ARCHIVED, True),
        ("append_only", ErrorCode.INTERNAL_ERROR, False),
        ("something else", ErrorCode.INTERNAL_ERROR, False),
    ],
)
def test_trigger_messages(message: str, code: ErrorCode, known: bool):
    result = translate_database_error("P0001", message)
    assert result.error.code is code
    assert result.known is known


def test_other_sqlstate_is_internal():
    assert translate_database_error("23505", "page_sealed").error.code is ErrorCode.INTERNAL_ERROR


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, "fr"),
        ("", "fr"),
        ("en-GB,en;q=0.9", "en"),
        ("de-DE, en;q=0.5, fr;q=0.8", "fr"),
        ("fr;q=0, en;q=0.1", "en"),
        ("ln, sw", "fr"),
        ("en;q=abc", "fr"),
    ],
)
def test_negotiate_locale(header: str | None, expected: str):
    assert i18n.negotiate_locale(header) == expected


def test_translate_fallbacks():
    assert i18n.translate("app.name", "ln") == "Kimoko"
    assert i18n.translate("missing.key") == "missing.key"


def test_request_id_from_client_is_kept_only_if_well_formed():
    assert correlation.accept_or_generate("abc-12345678") == "abc-12345678"
    generated = correlation.accept_or_generate("bad id\nforged")
    assert generated.startswith("req_")
    assert correlation.accept_or_generate(None).startswith("req_")


def test_a_known_unique_constraint_is_a_business_error_and_others_are_not():
    taken = translate_database_error(
        "23505", 'duplicate key value violates unique constraint "uq_document_org_slug"'
    )
    assert taken.known
    assert taken.error.code is ErrorCode.SLUG_TAKEN
    other = translate_database_error(
        "23505", 'duplicate key value violates unique constraint "uq_page_document_number"'
    )
    assert not other.known
    assert other.error.code is ErrorCode.INTERNAL_ERROR
