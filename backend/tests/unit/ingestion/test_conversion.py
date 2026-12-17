"""Plan, limits, ZIP rules and page order of an import (E7.2b; ADR 0048; SEC-09). Pure."""

from __future__ import annotations

import pytest

from kimoko.modules.ingestion.domain.conversion import (
    DEFAULT_MAX_PAGES,
    DEFAULT_TIMEOUT_SECONDS,
    ZIP_MAX_ENTRIES,
    ZIP_MAX_UNCOMPRESSED,
    ConversionError,
    ConversionKind,
    ConversionLimits,
    ZipEntry,
    check_zip_entries,
    natural_key,
    office_extension,
    plan_for,
)
from kimoko.modules.ingestion.domain.uploads import UploadPurpose, allowed_media_types

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _entry(name: str, size: int = 1000, packed: int = 900, **kwargs: object) -> ZipEntry:
    return ZipEntry(name, packed, size, **kwargs)  # type: ignore[arg-type]


def _code(entries: list[ZipEntry], max_pages: int = 1000) -> str:
    with pytest.raises(ConversionError) as error:
        check_zip_entries(entries, max_pages=max_pages)
    return error.value.code


# --- plan ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("media_type", "kind"),
    [
        (DOCX, ConversionKind.OFFICE),
        ("application/vnd.ms-excel", ConversionKind.OFFICE),
        ("application/pdf", ConversionKind.PDF),
        ("image/tiff", ConversionKind.IMAGE),
        ("image/jpeg", ConversionKind.IMAGE),
        ("application/zip", ConversionKind.ZIP_IMAGES),
    ],
)
def test_the_plan_follows_the_verified_type(media_type: str, kind: ConversionKind):
    assert plan_for(media_type) is kind


@pytest.mark.parametrize("media_type", ["image/svg+xml", "text/html", "audio/wav", "", "video/mp4"])
def test_a_type_an_import_does_not_accept_has_no_plan(media_type: str):
    with pytest.raises(ConversionError) as error:
        plan_for(media_type)
    assert error.value.code == "unsupported"


def test_every_type_an_import_accepts_has_a_plan():
    for media_type in allowed_media_types(UploadPurpose.IMPORT):
        plan_for(media_type)


def test_the_office_extension_comes_from_the_type_only():
    assert office_extension(DOCX) == "docx"
    with pytest.raises(ConversionError):
        office_extension("application/pdf")


# --- limits (H-38) ------------------------------------------------------------------------------


def test_default_limits_are_those_of_the_decision():
    limits = ConversionLimits()
    assert (limits.max_pages, limits.timeout_seconds) == (1000, 300.0)
    assert ConversionLimits.from_settings({}) == limits


def test_limits_are_read_from_the_import_settings():
    limits = ConversionLimits.from_settings(
        {"import": {"max_pages": 200, "conversion_timeout_seconds": 60}}
    )
    assert (limits.max_pages, limits.timeout_seconds) == (200, 60.0)


@pytest.mark.parametrize(
    "section",
    [
        {"max_pages": 0},
        {"max_pages": -5},
        {"max_pages": True},
        {"max_pages": "200"},
        {"max_pages": 10**9},
        {"conversion_timeout_seconds": 0},
        {"conversion_timeout_seconds": 10**6},
        {"conversion_timeout_seconds": "60"},
        {"conversion_timeout_seconds": False},
    ],
)
def test_a_malformed_setting_keeps_the_default(section: dict[str, object]):
    limits = ConversionLimits.from_settings({"import": section})
    assert (limits.max_pages, limits.timeout_seconds) == (
        DEFAULT_MAX_PAGES,
        DEFAULT_TIMEOUT_SECONDS,
    )


def test_a_section_that_is_not_a_mapping_keeps_the_defaults():
    assert ConversionLimits.from_settings({"import": [1, 2]}) == ConversionLimits()


# --- natural order ------------------------------------------------------------------------------


def test_pages_come_in_natural_order():
    names = ["p10.png", "p2.png", "p1.png", "P3.png", "p20.png"]
    assert sorted(names, key=natural_key) == ["p1.png", "p2.png", "P3.png", "p10.png", "p20.png"]


def test_natural_order_is_total_when_names_differ_by_case_only():
    assert sorted(["a.png", "A.png"], key=natural_key) == sorted(
        ["A.png", "a.png"], key=natural_key
    )


def test_natural_order_compares_directories_first():
    names = ["b/1.png", "a/10.png", "a/2.png"]
    assert sorted(names, key=natural_key) == ["a/2.png", "a/10.png", "b/1.png"]


# --- ZIP (SEC-09) -------------------------------------------------------------------------------


def test_a_clean_zip_gives_its_images_in_page_order():
    entries = [
        _entry("scans/p10.jpg"),
        _entry("scans/p2.JPG"),
        _entry("scans/", 0, 0, is_directory=True),
    ]
    assert check_zip_entries(entries, max_pages=10) == ("scans/p2.JPG", "scans/p10.jpg")


def test_more_than_1000_entries_fail():
    entries = [_entry(f"{i}.png") for i in range(ZIP_MAX_ENTRIES + 1)]
    assert _code(entries) == "zip_too_many_entries"


def test_exactly_1000_entries_pass():
    entries = [_entry(f"{i}.png") for i in range(ZIP_MAX_ENTRIES)]
    assert len(check_zip_entries(entries, max_pages=1000)) == 1000


def test_more_than_the_page_limit_fails():
    assert (
        _code([_entry("1.png"), _entry("2.png"), _entry("3.png")], max_pages=2) == "too_many_pages"
    )


def test_more_than_2_gib_decompressed_fails():
    big = ZIP_MAX_UNCOMPRESSED // 2 + 1
    entries = [_entry("1.png", big, big // 50), _entry("2.png", big, big // 50)]
    assert _code(entries) == "zip_too_large"


def test_a_ratio_above_100_fails():
    assert _code([_entry("bomb.png", 101_000, 1000)]) == "zip_ratio"


def test_a_ratio_of_exactly_100_passes():
    assert check_zip_entries([_entry("ok.png", 100_000, 1000)], max_pages=5) == ("ok.png",)


def test_a_non_empty_entry_stored_in_zero_bytes_is_a_ratio_failure():
    assert _code([_entry("lie.png", 500, 0)]) == "zip_ratio"


@pytest.mark.parametrize(
    "name", ["inner.zip", "x/inner.ZIP", "a.7z", "a.rar", "a.tar", "a.gz", "d.docx"]
)
def test_a_nested_archive_fails(name: str):
    assert _code([_entry("1.png"), _entry(name)]) == "zip_nested"


@pytest.mark.parametrize(
    "name",
    [
        "/etc/passwd.png",
        "../x.png",
        "a/../../x.png",
        "a\\..\\x.png",
        "C:/x.png",
        "C:\\x.png",
        "a\x00.png",
    ],
)
def test_an_unsafe_path_fails(name: str):
    assert _code([_entry(name)]) == "zip_unsafe_path"


def test_a_name_that_only_contains_two_dots_is_not_a_traversal():
    assert check_zip_entries([_entry("a..b.png")], max_pages=5) == ("a..b.png",)


def test_a_symbolic_link_fails():
    link = 0o120777
    assert _code([_entry("1.png"), _entry("link.png", 10, 10, unix_mode=link)]) == "zip_symlink"


def test_a_regular_file_mode_is_not_a_link():
    assert check_zip_entries([_entry("1.png", unix_mode=0o100644)], max_pages=5) == ("1.png",)


@pytest.mark.parametrize(
    "name", ["notes.txt", "page.pdf", "x.svg", "x.html", "x.heic", "noext", ".DS_Store"]
)
def test_anything_that_is_not_an_allowed_image_fails(name: str):
    assert _code([_entry("1.png"), _entry(name)]) == "zip_unsupported_entry"


def test_a_zip_without_images_fails():
    assert _code([_entry("d/", 0, 0, is_directory=True)]) == "zip_empty"
    assert _code([]) == "zip_empty"
