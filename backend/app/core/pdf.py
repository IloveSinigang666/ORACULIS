"""Minimal dependency-free PDF writer (#125, #134).

Generates a plain text PDF (Helvetica) with pagination — enough for report and
case exports without pulling in ReportLab. Text is Latin-1 with replacements;
long lines are wrapped by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class _Page:
    lines: list[str]


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(line: str, width: int = 95) -> list[str]:
    if len(line) <= width:
        return [line]
    wrapped: list[str] = []
    while len(line) > width:
        split = line.rfind(" ", 0, width)
        split = split if split > width // 2 else width
        wrapped.append(line[:split])
        line = line[split:].lstrip()
    if line:
        wrapped.append(line)
    return wrapped


def text_pdf(title: str, lines: list[str]) -> bytes:
    """Build a paginated US-Letter PDF from a title + text lines."""
    body: list[str] = []
    if title:
        body.extend(_wrap(title, 70))
        body.append("")
    for line in lines:
        body.extend(_wrap(line))

    lines_per_page = 46
    pages = [body[i : i + lines_per_page] for i in range(0, max(len(body), 1), lines_per_page)]
    if not pages:
        pages = [[]]

    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    # Reserve object numbers: 1 catalog, 2 pages, 3 font, then pages/content.
    catalog_num = add(b"")  # placeholder
    pages_num = add(b"")  # placeholder
    font_num = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    page_nums: list[int] = []
    for index, page_lines in enumerate(pages):
        operations = ["BT", "/F1 11 Tf", "54 742 Td", "15 TL"]
        if index == 0 and title:
            # First page: title in a larger face, then reset.
            operations = ["BT", "/F1 15 Tf", "54 760 Td", "18 TL"]
            operations.append(f"({_escape(title[:95])}) Tj")
            operations.append("ET")
            operations.append("BT")
            operations.append("/F1 11 Tf")
            operations.append("54 726 Td")
            operations.append("15 TL")
            page_lines = [line for line in page_lines if line != title]
        for line in page_lines:
            safe = _escape(line.encode("latin-1", "replace").decode("latin-1"))
            operations.append(f"({safe}) Tj T*")
        operations.append("ET")
        stream = "\n".join(operations).encode("latin-1", "replace")
        content_num = add(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )
        page_num = add(
            (
                f"<< /Type /Page /Parent {pages_num} 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_num} 0 R >> >> "
                f"/Contents {content_num} 0 R >>"
            ).encode()
        )
        page_nums.append(page_num)

    kids = " ".join(f"{num} 0 R" for num in page_nums)
    objects[catalog_num - 1] = f"<< /Type /Catalog /Pages {pages_num} 0 R >>".encode()
    objects[pages_num - 1] = (
        f"<< /Type /Pages /Count {len(page_nums)} /Kids [{kids}] >>".encode()
    )

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"

    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_num} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(output)
