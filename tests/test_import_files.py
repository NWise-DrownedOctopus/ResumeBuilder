"""Import from an uploaded .docx or PDF: the text is extracted locally and goes through the same Import."""

import pytest

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import CoreError, ResumeBuilder
from resume_files import make_docx, make_pdf

EXTRACTION = {
    "contact": {"name": "Casey Morgan"},
    "sections": [
        {
            "name": "Experience",
            "positions": [
                {
                    "organization": "Bluebird Foods",
                    "title": "Data Analyst",
                    "start": "2022-01",
                    "end": "present",
                    "highlights": ["Built a sales dashboard used by 30 store managers"],
                }
            ],
        }
    ],
}


class FakeAI:
    """Stands in for Claude, recording the text it was asked to extract from."""

    def __init__(self):
        self.calls = []

    def extract_career_record(self, text):
        self.calls.append(text)
        return EXTRACTION


@pytest.fixture
def ai():
    return FakeAI()


@pytest.fixture
def core(data_dir, ai):
    return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)


def test_a_docx_resume_is_imported_from_its_text_including_tables_and_header(core, ai, data_dir):
    upload = make_docx(
        ["Data analyst who turns messy spreadsheets into dashboards.", "EXPERIENCE", "Data Analyst, Bluebird Foods"],
        table=[["Languages", "Python, SQL"]],
        header="Casey Morgan · casey.morgan@example.com",
    )

    draft = core.import_file("Casey Morgan resume.DOCX", upload)

    assert draft.contact.name == "Casey Morgan"
    [text] = ai.calls
    lines = text.splitlines()
    assert lines[0] == "Casey Morgan · casey.morgan@example.com"
    assert "Data analyst who turns messy spreadsheets into dashboards." in lines
    assert "Data Analyst, Bluebird Foods" in lines
    assert any("Languages" in line and "Python, SQL" in line for line in lines)
    assert core.load_import_draft() == draft
    assert [p.name for p in data_dir.iterdir()] == ["career-record.json", "import-draft.json"]


def test_a_pdf_resume_is_imported_from_its_text(core, ai, data_dir):
    upload = make_pdf(["Casey Morgan", "Data Analyst, Bluebird Foods (2022 - present)", "Built a sales dashboard"])

    draft = core.import_file("resume.pdf", upload)

    assert draft.sections[0].positions[0].organization == "Bluebird Foods"
    [text] = ai.calls
    assert "Casey Morgan" in text
    assert "Data Analyst, Bluebird Foods (2022 - present)" in text
    assert "Built a sales dashboard" in text
    assert [p.name for p in data_dir.iterdir()] == ["career-record.json", "import-draft.json"]


@pytest.mark.parametrize(
    "filename, content",
    [
        ("scan.pdf", make_pdf([])),
        ("blank.docx", make_docx([])),
    ],
)
def test_a_file_with_no_text_suggests_pasting_instead(core, ai, data_dir, filename, content):
    with pytest.raises(CoreError, match="no text.*paste") as error:
        core.import_file(filename, content)

    assert filename in str(error.value)
    assert ai.calls == []
    assert not (data_dir / "import-draft.json").exists()


@pytest.mark.parametrize(
    "filename, content",
    [
        ("resume.pdf", b"this is not really a PDF"),
        ("resume.docx", b"this is not really a Word file"),
        ("resume.docx", make_pdf(["Casey Morgan"])),
    ],
)
def test_an_unreadable_file_says_so_and_suggests_pasting(core, ai, data_dir, filename, content):
    with pytest.raises(CoreError, match="couldn't be read.*paste"):
        core.import_file(filename, content)

    assert ai.calls == []
    assert not (data_dir / "import-draft.json").exists()


@pytest.mark.parametrize("filename", ["resume.doc", "resume.txt", "resume.odt", "resume"])
def test_an_unsupported_file_type_is_refused(core, ai, filename):
    with pytest.raises(CoreError, match=r"only \.docx and PDF.*paste"):
        core.import_file(filename, b"Casey Morgan")

    assert ai.calls == []


def test_no_file_chosen_asks_for_one(core, ai):
    with pytest.raises(CoreError, match="Choose"):
        core.import_file("", b"")

    assert ai.calls == []


def test_a_file_import_is_refused_when_the_career_record_has_content(core, ai, write_record, jordan):
    write_record(jordan)

    with pytest.raises(CoreError, match="only fills an empty Career Record"):
        core.import_file("resume.pdf", make_pdf(["Casey Morgan"]))

    assert ai.calls == []
