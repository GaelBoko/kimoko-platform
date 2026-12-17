"""Small PDFs written by hand, for the tests of the text layer (E6.1b). No tool, no network."""

from __future__ import annotations

from io import BytesIO

__all__ = ["blank_pdf", "encrypted_pdf", "text_pdf"]


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", rb"\(").replace(b")", rb"\)")


def text_pdf(*pages: str) -> bytes:
    """A PDF with one line of text per page (Helvetica, WinAnsi: French accents work)."""
    objects: list[bytes] = [
        b"",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    kids: list[int] = []
    for text in pages:
        stream = b"BT /F1 14 Tf 72 720 Td (" + _escape(text) + b") Tj ET"
        content = len(objects) + 1
        objects.append(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )
        page = len(objects) + 1
        kids.append(page)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources"
            b" << /Font << /F1 3 0 R >> >> /Contents " + str(content).encode() + b" 0 R >>"
        )
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = (
        b"<< /Type /Pages /Count "
        + str(len(kids)).encode()
        + b" /Kids ["
        + b" ".join(f"{k} 0 R".encode() for k in kids)
        + b"] >>"
    )
    return _assemble(objects)


def _assemble(objects: list[bytes]) -> bytes:
    out = BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def blank_pdf(pages: int = 1) -> bytes:
    """What a scan looks like to a text reader: pages and no text at all."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=595, height=842)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def encrypted_pdf(text: str, password: str) -> bytes:
    """A PDF that asks for a password to be opened."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(BytesIO(text_pdf(text))))
    writer.encrypt(password)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
