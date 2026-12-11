"""Checking a Resume template against the placeholder contract and the design rules, through the application core."""

import base64
import io
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import ResumeBuilder

ALL_PLACEHOLDERS = [
    "{{ contact.name }}",
    "{{ summary }}",
    "{%p for section in sections %}",
    "{{ section.name }}",
    "{%p endfor %}",
    "{%p for group in skill_groups %}",
    "{{ group.name }}: {{ group.skills }}",
    "{%p endfor %}",
]


TEXT_BOX = (
    '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:v="urn:schemas-microsoft-com:vml"><w:pict><v:shape><v:textbox><w:txbxContent>'
    "<w:p><w:r><w:t>Sidebar</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
)

# A 1x1 PNG, standing in for an icon.
ICON = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def make_template(path: Path, paragraphs: list[str], build=None) -> Path:
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    if build:
        build(doc)
    doc.save(path)
    return path


def check(data_dir: Path, template: Path) -> list[str]:
    return ResumeBuilder(data_dir, template).check_template()


def test_the_starter_template_has_no_problems(data_dir):
    assert check(data_dir, TEMPLATE_PATH) == []


def test_missing_placeholders_are_named(data_dir, tmp_path):
    template = make_template(tmp_path / "t.docx", ["{{ contact.name }}"])

    assert check(data_dir, template) == [
        "The Resume template is missing these placeholders: sections, skill_groups, summary. "
        "See docs/template-placeholders.md."
    ]


def test_a_table_is_reported(data_dir, tmp_path):
    template = make_template(tmp_path / "t.docx", ALL_PLACEHOLDERS, lambda doc: doc.add_table(rows=1, cols=2))

    assert check(data_dir, template) == [
        "The Resume template contains a table. Applicant tracking systems can misread tables, "
        "so lay the Resume out with paragraphs and tab stops instead."
    ]


def test_a_text_box_is_reported(data_dir, tmp_path):
    template = make_template(
        tmp_path / "t.docx", ALL_PLACEHOLDERS, lambda doc: doc.paragraphs[0]._p.append(parse_xml(TEXT_BOX))
    )

    assert check(data_dir, template) == [
        "The Resume template contains a text box. Applicant tracking systems often skip text in text boxes, "
        "so put that text in ordinary paragraphs."
    ]


def test_an_image_or_icon_is_reported(data_dir, tmp_path):
    template = make_template(tmp_path / "t.docx", ALL_PLACEHOLDERS, lambda doc: doc.add_picture(io.BytesIO(ICON)))

    assert check(data_dir, template) == [
        "The Resume template contains an image or icon. Applicant tracking systems can't read images, "
        "so use text instead, for example \"Email:\" rather than an envelope icon."
    ]


def test_more_than_one_column_is_reported(data_dir, tmp_path):
    def two_columns(doc):
        doc.sections[0]._sectPr.append(
            parse_xml('<w:cols xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:num="2"/>')
        )

    template = make_template(tmp_path / "t.docx", ALL_PLACEHOLDERS, two_columns)

    assert check(data_dir, template) == [
        "The Resume template is laid out in more than one column. Applicant tracking systems can read "
        "columns in the wrong order, so use a single column."
    ]


def test_an_image_in_the_page_header_is_reported(data_dir, tmp_path):
    def header_icon(doc):
        doc.sections[0].header.paragraphs[0].add_run().add_picture(io.BytesIO(ICON))

    template = make_template(tmp_path / "t.docx", ALL_PLACEHOLDERS, header_icon)

    assert len(check(data_dir, template)) == 1
    assert "contains an image or icon" in check(data_dir, template)[0]


def test_a_file_that_is_not_a_word_document_is_reported(data_dir, tmp_path):
    template = tmp_path / "t.docx"
    template.write_bytes(b"%PDF-1.4 not a Word document")

    assert check(data_dir, template) == [
        f"The Resume template at {template} isn't a Word (.docx) file. "
        "In Google Docs, download it with File > Download > Microsoft Word (.docx)."
    ]


def test_every_problem_is_reported_together(data_dir, tmp_path):
    template = make_template(tmp_path / "t.docx", ["{{ contact.name }}"], lambda doc: doc.add_table(rows=1, cols=1))

    problems = check(data_dir, template)

    assert len(problems) == 2
    assert "missing these placeholders" in problems[0]
    assert "contains a table" in problems[1]


def test_a_missing_template_file_is_reported(data_dir, tmp_path):
    assert check(data_dir, tmp_path / "nowhere.docx") == [
        f"The Resume template is missing: expected it at {tmp_path / 'nowhere.docx'}"
    ]
