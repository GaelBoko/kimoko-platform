"""Sizes and engine identity of the derivatives, and the worker that makes them (E6.3a; ADR 0043).

The worker runs here in the test process, with real Pillow and pypdfium2: what crosses a process
boundary is bytes in, bytes out.
"""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from kimoko.modules.ingestion.domain import derivatives
from kimoko.modules.ingestion.domain.derivatives import DerivativeError, fit, wants_light_copy
from kimoko.modules.ingestion.providers import _derivative_worker as worker
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf, text_pdf

CANARY = "canari-e63a-exif"


def _image(width: int, height: int, fmt: str = "PNG", **save: object) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format=fmt, **save)
    return buffer.getvalue()


def _webp(blob: bytes) -> Image.Image:
    image = Image.open(BytesIO(blob))
    assert image.format == "WEBP"
    return image


@pytest.mark.parametrize(
    ("size", "edge", "expected"),
    [
        ((4000, 3000), 1600, (1600, 1200)),
        ((3000, 4000), 320, (240, 320)),
        ((300, 200), 320, (300, 200)),  # never enlarged
        ((320, 320), 320, (320, 320)),
        ((10000, 1), 320, (320, 1)),  # never below one pixel
    ],
)
def test_an_image_is_reduced_on_its_longest_side_and_never_enlarged(size, edge, expected):
    assert fit(*size, edge) == expected


def test_a_light_copy_only_exists_if_the_image_is_larger_than_it():
    assert wants_light_copy(1601, 10)
    assert not wants_light_copy(1600, 1600)


def test_the_version_of_a_run_names_the_library_and_our_parameters():
    assert derivatives.engine_version("11.0.0") == "11.0.0/1"


def test_a_large_image_gets_a_thumbnail_and_a_light_copy():
    made = {
        kind: (blob, w, h)
        for kind, blob, w, h in worker.image_derivatives(_image(3200, 2000), 10**9)
    }
    assert set(made) == {"thumbnail", "light_copy"}
    assert made["thumbnail"][1:] == (320, 200)
    assert made["light_copy"][1:] == (1600, 1000)
    assert _webp(made["light_copy"][0]).size == (1600, 1000)


def test_a_small_image_gets_a_thumbnail_only():
    (made,) = worker.image_derivatives(_image(800, 600), 10**9)
    assert made[0] == "thumbnail"
    assert made[2:] == (320, 240)


def test_nothing_of_the_original_goes_through_not_even_its_exif():
    exif = Image.Exif()
    exif[0x010E] = CANARY  # ImageDescription
    exif[0x013B] = CANARY  # Artist
    original = _image(2000, 1000, "JPEG", exif=exif.tobytes())
    assert CANARY.encode() in original
    for _, blob, _, _ in worker.image_derivatives(original, 10**9):
        assert CANARY.encode() not in blob
        assert not _webp(blob).info.get("exif")


def test_the_orientation_of_a_photo_is_applied():
    exif = Image.Exif()
    exif[0x0112] = 6  # rotated a quarter turn: the pixels are 400 wide, the photo is 300 wide
    original = _image(400, 300, "JPEG", exif=exif.tobytes())
    (made,) = worker.image_derivatives(original, 10**9)
    assert made[2:] == (240, 320)


def test_transparency_is_kept():
    buffer = BytesIO()
    Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(buffer, format="PNG")
    (made,) = worker.image_derivatives(buffer.getvalue(), 10**9)
    assert _webp(made[1]).mode == "RGBA"


def test_an_image_over_the_pixel_limit_is_refused_before_it_is_decoded():
    with pytest.raises(DerivativeError) as error:
        worker.image_derivatives(_image(200, 100), 10_000)
    assert error.value.code == "too_large"


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"x" * 40])
def test_what_is_not_an_image_is_unreadable(data: bytes):
    with pytest.raises(DerivativeError) as error:
        worker.image_derivatives(data, 10**9)
    assert error.value.code == "unreadable"


def test_the_first_page_of_a_pdf_gives_a_thumbnail():
    (made,) = worker.pdf_thumbnail(text_pdf("Premiere", "Deuxieme"), 10**9)
    assert made[0] == "thumbnail"
    assert max(made[2:]) == 320
    assert _webp(made[1]).size == made[2:]


def test_a_pdf_that_cannot_be_opened_is_unreadable():
    for data in (b"%PDF-1.4 broken", encrypted_pdf("secret", "pw")):
        with pytest.raises(DerivativeError) as error:
            worker.pdf_thumbnail(data, 10**9)
        assert error.value.code == "unreadable"


def test_a_page_over_the_pixel_limit_is_refused():
    with pytest.raises(DerivativeError) as error:
        worker.pdf_thumbnail(blank_pdf(1), 100)
    assert error.value.code == "too_large"


def test_a_small_image_gets_a_light_copy_when_asked_for_the_public_copy_never_enlarged():
    made = worker.image_derivatives(_image(800, 600), 10**9, always_light=True)
    assert [(kind, w, h) for kind, _, w, h in made] == [
        ("thumbnail", 320, 240),
        ("light_copy", 800, 600),
    ]
    assert _webp(made[1][1]).size == (800, 600)


def test_without_always_light_a_small_image_still_gets_a_thumbnail_only():
    assert [kind for kind, *_ in worker.image_derivatives(_image(800, 600), 10**9)] == ["thumbnail"]


def test_always_light_on_a_large_image_still_reduces_it():
    made = worker.image_derivatives(_image(3200, 2000), 10**9, always_light=True)
    assert [(kind, w, h) for kind, _, w, h in made][1] == ("light_copy", 1600, 1000)
