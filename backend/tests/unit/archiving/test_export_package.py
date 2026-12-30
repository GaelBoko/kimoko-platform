"""BagIt export package and its verifier (E13.4a, ADR 0093; C3, C4, C5, INV-11)."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kimoko.core.clock import FrozenClock
from kimoko.core.ids import new_id
from kimoko.modules.archiving.domain.export_package import (
    ExportDocument,
    ExportFile,
    ExportIntegrityError,
    ExportPage,
    ExportTombstone,
    build_tag_files,
    payload_layout,
)
from kimoko.modules.archiving.export_tools import verify_export

BACKEND = Path(__file__).resolve().parents[3]
VERIFIER = BACKEND / "src/kimoko/modules/archiving/export_tools/verify_export.py"
NOW = FrozenClock(datetime(2026, 12, 30, 9, 0, tzinfo=UTC)).now()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _page(
    number: int, blocks: list[bytes], proof: bytes | None
) -> tuple[ExportPage, dict[str, bytes]]:
    """A sealed page whose manifest names the digests of its rendition, blocks and proof."""
    rendition = b"%PDF-1.7 page " + str(number).encode()
    consent = new_id()
    manifest = json.dumps({
        "page": {"number": number},
        "archival_rendition": {"sha256": _sha(rendition)},
        "blocks": [{"position": i, "file": {"sha256": _sha(b)}} for i, b in enumerate(blocks, 1)],
        "consents": [{"proof_sha256": None if proof is None else _sha(proof)}],
    }).encode()  # fmt: skip
    files = [("manifest", "", "application/json", manifest),
             ("archival_rendition", "", "application/pdf", rendition)]  # fmt: skip
    files += [("block_file", str(i), "image/png", b) for i, b in enumerate(blocks, 1)]
    if proof is not None:
        files.append(("consent_proof", str(consent), "application/pdf", proof))
    exported = tuple(ExportFile(r, k, m, _sha(b), len(b)) for r, k, m, b in files)
    page = ExportPage(number, _sha(manifest), NOW, exported)
    pairs = zip(exported, files, strict=True)
    return page, {f"{number}:{f.role}:{f.key}": b for f, (*_, b) in pairs}


def _document(
    pages: list[ExportPage], tombstones: tuple[ExportTombstone, ...] = ()
) -> ExportDocument:
    return ExportDocument(
        new_id(), new_id(), "org", "Organisation fictive", new_id(), "fonds", "Fonds fictif",
        "sealed", NOW, "Autrice fictive", ("fr",), tuple(pages), tombstones,
        NOW + timedelta(days=1), "0.1.0",
    )  # fmt: skip


def _bag(document: ExportDocument, contents: dict[str, bytes]) -> dict[str, bytes]:
    files = dict(build_tag_files(document, VERIFIER.read_bytes()))
    for path, file in payload_layout(document).items():
        files[path] = contents[f"{int(path.split('/')[2])}:{file.role}:{file.key}"]
    return files


def _write(root: Path, files: dict[str, bytes]) -> Path:
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    return root


def _sample() -> tuple[ExportDocument, dict[str, bytes]]:
    first, a = _page(1, [b"image one", b"image two"], b"consent proof")
    second, b = _page(3, [b"image three"], None)
    tomb = ExportTombstone(2, "a" * 64, NOW, NOW, "Page retirée", crypto_shredded=True)
    return _document([first, second], (tomb,)), a | b


def test_a_built_package_verifies(tmp_path: Path):
    document, contents = _sample()
    files = _bag(document, contents)
    assert verify_export.verify(_write(tmp_path, files)) == []
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w") as bag:
        for name, data in files.items():
            bag.writestr(f"fonds/{name}", data)
    assert verify_export.main(["verify_export.py", str(archive)]) == 0


def test_a_withdrawn_page_is_a_tombstone_without_content():
    document, contents = _sample()
    files = _bag(document, contents)
    assert not [n for n in files if n.startswith("data/pages/0002/")]
    tomb = next(p for p in json.loads(files["index.json"])["pages"] if p["number"] == 2)
    assert tomb == {
        "number": 2, "state": "withdrawn", "sealed_hash": "a" * 64,
        "sealed_at": tomb["sealed_at"], "withdrawn_at": tomb["withdrawn_at"],
        "public_notice": "Page retirée", "crypto_shredded": True,
    }  # fmt: skip
    assert b"deaccession" in files["premis.xml"]
    assert b"consents/" in files["manifest-sha256.txt"]  # C4


def test_an_exported_file_of_a_withdrawn_page_fails(tmp_path: Path):
    document, contents = _sample()
    files = _bag(document, contents)
    files["data/pages/0002/rendition.pdf"] = b"leak"
    files["manifest-sha256.txt"] += f"{_sha(b'leak')}  data/pages/0002/rendition.pdf\n".encode()
    problems = verify_export.verify(_write(tmp_path, files))
    assert any("withdrawn" in p for p in problems)


def test_a_manifest_that_does_not_match_its_seal_is_refused():
    page, _ = _page(1, [b"x"], None)
    broken = ExportPage(1, "b" * 64, NOW, page.files)
    with pytest.raises(ExportIntegrityError):
        build_tag_files(_document([broken]), b"")


def test_sealed_content_left_out_is_detected(tmp_path: Path):
    page, contents = _page(1, [b"image"], None)
    partial = ExportPage(
        1, page.sealed_hash, NOW, tuple(f for f in page.files if f.role != "block_file")
    )
    document = _document([partial])
    problems = verify_export.verify(_write(tmp_path, _bag(document, contents)))
    assert any("not in the export" in p for p in problems)


@settings(max_examples=40, deadline=None)
@given(
    blocks=st.lists(st.binary(min_size=1, max_size=64), min_size=1, max_size=3),
    proof=st.none() | st.binary(min_size=1, max_size=32),
    target=st.integers(min_value=0),
    offset=st.integers(min_value=0),
    flip=st.integers(min_value=1, max_value=255),
)
def test_any_single_byte_alteration_is_detected(
    blocks: list[bytes], proof: bytes | None, target: int, offset: int, flip: int
):
    page, contents = _page(1, blocks, proof)
    files = _bag(_document([page]), contents)
    with tempfile.TemporaryDirectory() as directory:
        assert verify_export.verify(_write(Path(directory), files)) == []
    name = sorted(files)[target % len(files)]
    data = bytearray(files[name])
    data[offset % len(data)] ^= flip
    files[name] = bytes(data)
    with tempfile.TemporaryDirectory() as directory:
        assert verify_export.verify(_write(Path(directory), files)) != []


def test_an_unsafe_name_is_refused():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bag:
        bag.writestr("bagit.txt", "BagIt-Version: 1.0\n")
        bag.writestr("data/../../evil", "x")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory, "evil.zip")
        path.write_bytes(archive.getvalue())
        assert verify_export.verify(path) == ["unsafe file name in the package"]


def test_the_shipped_copy_is_identical():
    assert (BACKEND / "scripts/verify_export.py").read_bytes() == VERIFIER.read_bytes()
