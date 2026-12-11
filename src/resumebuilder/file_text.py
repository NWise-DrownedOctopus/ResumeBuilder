"""Reading the text out of an uploaded resume file (.docx or PDF), locally, without Word or LibreOffice."""

from __future__ import annotations

from io import BytesIO
from pathlib import PurePath

from docx import Document
from docx.table import Table
from pypdf import PdfReader

KINDS = {".docx": "Word (.docx)", ".pdf": "PDF"}


class Unsupported(Exception):
    """The file isn't a kind Import can read."""


class Unreadable(Exception):
    """The file claims to be a .docx or PDF but couldn't be opened as one. args[0] names the kind."""


def kind_of(filename: str) -> str:
    """The kind of file, from its extension, as shown to the user; Unsupported if Import can't read it."""
    kind = KINDS.get(PurePath(filename).suffix.lower())
    if kind is None:
        raise Unsupported()
    return kind


def extract_text(filename: str, data: bytes) -> str:
    """The file's text, one paragraph or line per line; empty if it has none (such as a scanned PDF)."""
    kind = kind_of(filename)
    try:
        lines = _pdf_lines(data) if kind == "PDF" else _docx_lines(data)
    # The parsers raise many kinds of error on a damaged or mislabelled file; all mean the same here.
    except Exception:
        raise Unreadable(kind) from None
    return "\n".join(line.strip() for line in lines if line.strip())


def _docx_lines(data: bytes) -> list[str]:
    document = Document(BytesIO(data))
    lines: list[str] = []
    # Contact details often sit in the page header, so it comes first. Sections can share a header.
    for section in document.sections:
        for paragraph in section.header.paragraphs:
            if paragraph.text.strip() and paragraph.text not in lines:
                lines.append(paragraph.text)
    for block in document.iter_inner_content():
        lines.extend(_table_lines(block) if isinstance(block, Table) else [block.text])
    return lines


def _table_lines(table: Table) -> list[str]:
    """One line per row, cells separated by " | ". A merged cell repeats across a row, so it's kept once."""
    lines = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            if cell.text.strip() and cell.text not in cells:
                cells.append(cell.text)
        lines.append(" | ".join(cells))
    return lines


def _pdf_lines(data: bytes) -> list[str]:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")  # Opens PDFs locked only against editing; a password-locked one fails to read.
    return [line for page in reader.pages for line in (page.extract_text() or "").splitlines()]
