"""Reading the text out of a resume file (.docx or PDF), locally, without Word or LibreOffice."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from pathlib import PurePath

from docx import Document
from docx.table import Table
from pypdf import PdfReader


class Unsupported(Exception):
    """The file isn't a kind Import can read."""


class Unreadable(Exception):
    """The file claims to be a .docx or PDF but couldn't be opened as one."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind  # As shown to the user, such as "PDF".


def extract_text(filename: str, data: bytes) -> str:
    """The file's text, one paragraph or line per line; empty if it has none (such as a scanned PDF)."""
    kind, read_lines = _reader_for(filename)
    try:
        lines = read_lines(data)
    # The parsers raise many kinds of error on a damaged or mislabelled file; all mean the same here.
    except Exception:
        raise Unreadable(kind) from None
    return "\n".join(line.strip() for line in lines if line.strip())


def _docx_lines(data: bytes) -> list[str]:
    document = Document(BytesIO(data))
    lines: list[str] = []
    # Contact details often sit in the page header or footer, or in a text box used as a sidebar, so those
    # come first. Sections can share a header, and Word stores each text box twice (a modern and a legacy
    # copy), so text already read is skipped.
    for section in document.sections:
        for paragraph in [*section.header.paragraphs, *section.footer.paragraphs]:
            _add_once(lines, paragraph.text)
    for paragraph in document.element.body.xpath(".//w:txbxContent//w:p"):
        _add_once(lines, "".join(paragraph.xpath(".//w:t/text()")))
    for block in document.iter_inner_content():
        lines.extend(_table_lines(block) if isinstance(block, Table) else [block.text])
    return lines


def _table_lines(table: Table) -> list[str]:
    """One line per row, cells separated by " | ". A merged cell repeats across a row, so it's kept once."""
    lines = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            _add_once(cells, cell.text)
        lines.append(" | ".join(cells))
    return lines


def _add_once(texts: list[str], text: str) -> None:
    if text.strip() and text not in texts:
        texts.append(text)


def _pdf_lines(data: bytes) -> list[str]:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")  # Opens PDFs locked only against editing; a password-locked one fails to read.
    return [line for page in reader.pages for line in (page.extract_text() or "").splitlines()]


# Each kind of file Import reads, by extension: its name as shown to the user, and how to read its lines.
_READERS: dict[str, tuple[str, Callable[[bytes], list[str]]]] = {
    ".docx": ("Word (.docx)", _docx_lines),
    ".pdf": ("PDF", _pdf_lines),
}


def _reader_for(filename: str) -> tuple[str, Callable[[bytes], list[str]]]:
    reader = _READERS.get(PurePath(filename).suffix.lower())
    if reader is None:
        raise Unsupported()
    return reader
