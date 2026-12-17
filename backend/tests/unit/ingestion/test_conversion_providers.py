"""Providers of an import: PDF split, images, ZIP of images, LibreOffice launch (E7.2b; ADR 0048).

The real LibreOffice runs in the image of `worker-ingest`; here a fake command stands in for it and
checks what we control: environment, profile copy, name of the copy, clean-up, time limit.
"""

from __future__ import annotations

import json
import sys
import textwrap
import time
import zipfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from kimoko.modules.ingestion.domain.conversion import ConversionError
from kimoko.modules.ingestion.providers import _conversion_worker
from kimoko.modules.ingestion.providers._spawn_pool import SpawnPool
from kimoko.modules.ingestion.providers.image_import import ImageImport
from kimoko.modules.ingestion.providers.libreoffice_converter import LibreOfficeConverter
from kimoko.modules.ingestion.providers.pypdf_splitter import PypdfSplitter
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf, text_pdf

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _image(fmt: str = "PNG", size: tuple[int, int] = (20, 10)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


def _zip(members: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
        if symlink is not None:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16
            archive.writestr(info, "target.png")
    return buffer.getvalue()


def _code(call: Callable[..., object], *args: object) -> str:
    with pytest.raises(ConversionError) as error:
        call(*args)
    return error.value.code


# --- PDF ----------------------------------------------------------------------------------------


def test_a_pdf_is_split_one_page_at_a_time():
    pages = _conversion_worker.split_pdf(text_pdf("un", "deux", "trois"), 10)
    assert len(pages) == 3
    import pypdf

    assert [len(pypdf.PdfReader(BytesIO(page)).pages) for page in pages] == [1, 1, 1]
    assert "deux" in pypdf.PdfReader(BytesIO(pages[1])).pages[0].extract_text()


def test_a_pdf_over_the_page_limit_is_refused():
    assert _code(_conversion_worker.split_pdf, blank_pdf(3), 2) == "too_many_pages"
    assert len(_conversion_worker.split_pdf(blank_pdf(3), 3)) == 3


def test_a_pdf_protected_by_a_password_is_refused_without_trying_to_open_it():
    assert _code(_conversion_worker.split_pdf, encrypted_pdf("secret", "pw"), 10) == "encrypted"


@pytest.mark.parametrize("data", [b"", b"not a pdf", b"%PDF-1.7\n" + b"x" * 50])
def test_a_damaged_pdf_is_unreadable(data: bytes):
    assert _code(_conversion_worker.split_pdf, data, 10) == "unreadable"


async def test_the_splitter_runs_in_a_process_of_its_own():
    splitter = PypdfSplitter(timeout_seconds=60)
    try:
        assert len(await splitter.split(blank_pdf(2), max_pages=5)) == 2
        with pytest.raises(ConversionError) as error:
            await splitter.split(encrypted_pdf("x", "pw"), max_pages=5)
        assert error.value.code == "encrypted"
    finally:
        splitter.close()
    assert splitter.library_version


# --- Images -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fmt", "media_type"),
    [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("TIFF", "image/tiff"), ("WEBP", "image/webp")],
)
def test_an_image_is_one_page_with_its_real_type(fmt: str, media_type: str):
    assert _conversion_worker.check_image(_image(fmt)) == media_type


def test_a_tiff_with_several_pages_is_refused():
    buffer = BytesIO()
    first = Image.new("RGB", (10, 10), "white")
    first.save(
        buffer, format="TIFF", save_all=True, append_images=[Image.new("RGB", (10, 10), "black")]
    )
    assert _code(_conversion_worker.check_image, buffer.getvalue()) == "multipage_tiff"


def test_an_image_over_the_pixel_limit_is_refused_on_its_header(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(_conversion_worker, "MAX_PIXELS", 100)
    assert _code(_conversion_worker.check_image, _image(size=(20, 10))) == "too_large"


@pytest.mark.parametrize("data", [b"", b"not an image", _image()[:40], _image("GIF")])
def test_what_is_not_a_readable_allowed_image_is_unreadable(data: bytes):
    assert _code(_conversion_worker.check_image, data) == "unreadable"


# --- ZIP of images ------------------------------------------------------------------------------


def test_a_zip_gives_its_images_in_natural_order_with_their_bytes():
    one, two = _image("PNG", (10, 10)), _image("JPEG", (12, 12))
    archive = _zip({"p10.png": one, "p2.jpg": two})
    images = _conversion_worker.read_zip_images(archive, 10)
    assert [(image.name, image.data) for image in images] == [("p2.jpg", two), ("p10.png", one)]


def test_a_zip_is_refused_on_the_rules_of_sec_09():
    png = _image()
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.png": png, "n.zip": b"x"}), 10)
        == "zip_nested"
    )
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.png": png, "n.txt": b"x"}), 10)
        == "zip_unsupported_entry"
    )
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.png": png}, symlink="l.png"), 10)
        == "zip_symlink"
    )
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"../a.png": png}), 10) == "zip_unsafe_path"
    )
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.png": png, "b.png": png}), 1)
        == "too_many_pages"
    )
    assert _code(_conversion_worker.read_zip_images, _zip({}), 10) == "zip_empty"


def test_a_zip_bomb_is_refused_on_its_ratio():
    bomb = _zip({"a.png": b"\0" * 2_000_000})
    assert _code(_conversion_worker.read_zip_images, bomb, 10) == "zip_ratio"


def test_an_entry_that_is_not_the_image_its_name_says_is_refused():
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.png": b"just text, not a PNG"}), 10)
        == "zip_unsupported_entry"
    )


def test_an_archive_in_disguise_is_refused():
    inner = _zip({"a.png": _image()})
    assert _code(_conversion_worker.read_zip_images, _zip({"a.png": inner}), 10) == "zip_nested"


def test_a_tiff_with_several_pages_inside_a_zip_is_refused():
    buffer = BytesIO()
    Image.new("RGB", (10, 10)).save(
        buffer, format="TIFF", save_all=True, append_images=[Image.new("RGB", (10, 10), "red")]
    )
    assert (
        _code(_conversion_worker.read_zip_images, _zip({"a.tif": buffer.getvalue()}), 10)
        == "multipage_tiff"
    )


def test_a_file_that_is_not_a_zip_is_unreadable():
    assert _code(_conversion_worker.read_zip_images, b"not a zip", 10) == "unreadable"


async def test_the_image_reader_runs_in_a_process_of_its_own():
    reader = ImageImport(timeout_seconds=60)
    try:
        assert await reader.check(_image("PNG")) == "image/png"
        images = await reader.read(_zip({"b.png": _image(), "a.png": _image()}), max_pages=5)
        assert [image.name for image in images] == ["a.png", "b.png"]
    finally:
        reader.close()


# --- The pool -----------------------------------------------------------------------------------


async def test_a_job_that_overruns_is_killed_and_the_pool_recovers():
    pool = SpawnPool()
    try:
        started = time.monotonic()
        with pytest.raises(ConversionError) as error:
            await pool.run(time.sleep, 60, limit=1.0)
        assert error.value.code == "timeout"
        assert time.monotonic() - started < 30
        assert await pool.run(abs, -3, limit=60.0) == 3
    finally:
        pool.close()


# --- LibreOffice launch (fake command) ----------------------------------------------------------

_FAKE = textwrap.dedent(
    """
    import json, os, pathlib, sys, time
    args = sys.argv[1:]
    if "--version" in args:
        print("LibreOffice 7.4.7.2 40(Build:2)")
        sys.exit(0)
    install = next(a for a in args if a.startswith("-env:UserInstallation="))
    outdir = pathlib.Path(args[args.index("--outdir") + 1])
    source = pathlib.Path(args[-1])
    pathlib.Path(MARKER).write_text(os.environ["HOME"])
    if source.suffix == ".ppt":
        time.sleep(60)
    if source.suffix == ".odp":
        sys.exit(3)
    if source.suffix == ".ods":
        sys.exit(0)  # exits cleanly and writes nothing
    profile = pathlib.Path(install.split("=", 1)[1].replace("file://", "").lstrip("/"))
    xcu = pathlib.Path(os.environ["HOME"]) / "profile" / "user" / "registrymodifications.xcu"
    facts = {
        "home": os.environ["HOME"],
        "cache": os.environ["XDG_CACHE_HOME"],
        "environment": sorted(os.environ),
        "source": source.name,
        "source_bytes": source.read_bytes().decode("latin-1"),
        "install": install,
        "has_profile": xcu.is_file(),
        "cwd": os.getcwd(),
    }
    (outdir / (source.stem + ".pdf")).write_bytes(b"%PDF-fake\\n" + json.dumps(facts).encode())
    """
)


@pytest.fixture
def fake(tmp_path: Path) -> tuple[LibreOfficeConverter, Path]:
    marker = tmp_path / "marker.txt"
    script = tmp_path / "fake_soffice.py"
    script.write_text(f"MARKER = {str(marker)!r}\n" + _FAKE, encoding="utf-8")
    profile = tmp_path / "profile-source" / "user"
    profile.mkdir(parents=True)
    (profile / "registrymodifications.xcu").write_text("<oor:items/>", encoding="utf-8")
    converter = LibreOfficeConverter(
        command=(sys.executable, str(script)), profile=tmp_path / "profile-source"
    )
    return converter, marker


def _exists(path: Path) -> bool:
    return path.exists()


def _facts(pdf: bytes) -> dict[str, object]:
    assert pdf.startswith(b"%PDF-fake")
    return json.loads(pdf.split(b"\n", 1)[1])


async def test_the_version_is_read_from_the_engine(fake: tuple[LibreOfficeConverter, Path]):
    converter, _ = fake
    assert await converter.version() == "7.4.7.2"


async def test_a_conversion_runs_in_a_directory_of_its_own_with_a_copy_of_the_profile(
    fake: tuple[LibreOfficeConverter, Path], monkeypatch: pytest.MonkeyPatch
):
    converter, marker = fake
    monkeypatch.setenv("KIMOKO_SECRET_FOR_TEST", "must-not-leak")
    pdf = await converter.to_pdf(b"PK-content", DOCX, timeout_seconds=60)
    facts = _facts(pdf)
    home = Path(str(facts["home"]))
    assert (
        facts["cache"] == facts["home"] == facts["cwd"]
    )  # HOME, cache and cwd: the temp directory
    assert facts["source"] == "input.docx"  # a name we chose, the extension of the verified type
    assert facts["source_bytes"] == "PK-content"
    assert facts["has_profile"] is True  # a copy of the hardened profile
    assert "KIMOKO_SECRET_FOR_TEST" not in facts["environment"]  # type: ignore[operator]
    assert str(facts["install"]).startswith("-env:UserInstallation=file:")
    assert not _exists(home)  # erased at the end
    assert marker.read_text() == str(home)


async def test_the_original_profile_is_left_untouched(
    fake: tuple[LibreOfficeConverter, Path], tmp_path: Path
):
    converter, _ = fake
    await converter.to_pdf(b"x", DOCX, timeout_seconds=60)
    assert sorted(p.name for p in (tmp_path / "profile-source").rglob("*") if p.is_file()) == [
        "registrymodifications.xcu"
    ]


async def test_two_conversions_never_share_a_directory(fake: tuple[LibreOfficeConverter, Path]):
    converter, _ = fake
    one = _facts(await converter.to_pdf(b"1", DOCX, timeout_seconds=60))
    two = _facts(await converter.to_pdf(b"2", DOCX, timeout_seconds=60))
    assert one["home"] != two["home"]


async def test_a_conversion_that_overruns_is_killed_and_cleaned(
    fake: tuple[LibreOfficeConverter, Path],
):
    converter, marker = fake
    started = time.monotonic()
    with pytest.raises(ConversionError) as error:
        await converter.to_pdf(b"x", "application/vnd.ms-powerpoint", timeout_seconds=2.0)
    assert error.value.code == "timeout"
    assert time.monotonic() - started < 30
    assert not _exists(Path(marker.read_text()))


@pytest.mark.parametrize(
    "media_type",
    [
        "application/vnd.oasis.opendocument.presentation",
        "application/vnd.oasis.opendocument.spreadsheet",
    ],
)
async def test_a_failure_or_an_empty_result_is_never_a_conversion(
    fake: tuple[LibreOfficeConverter, Path], media_type: str
):
    converter, _ = fake
    with pytest.raises(ConversionError) as error:
        await converter.to_pdf(b"x", media_type, timeout_seconds=60)
    assert error.value.code == "conversion_failed"


async def test_only_an_office_type_is_converted(fake: tuple[LibreOfficeConverter, Path]):
    converter, _ = fake
    with pytest.raises(ConversionError) as error:
        await converter.to_pdf(b"x", "application/pdf", timeout_seconds=60)
    assert error.value.code == "unsupported"


async def test_a_missing_engine_is_a_defect_of_the_image_not_of_the_document(tmp_path: Path):
    (tmp_path / "p").mkdir()
    converter = LibreOfficeConverter(command=("kimoko-no-such-binary",), profile=tmp_path / "p")
    with pytest.raises(RuntimeError):
        await converter.version()
    with pytest.raises(RuntimeError):
        await converter.to_pdf(b"x", DOCX, timeout_seconds=5)
