"""Import from a .docx or PDF file: the text is extracted locally and goes through the same Import."""

import pytest

from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import CoreError, InvalidDraft, ResumeBuilder
from import_fake_ai import FakeAI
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


@pytest.fixture
def ai():
    return FakeAI(EXTRACTION)


@pytest.fixture
def core(data_dir, ai):
    return ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)


def test_a_docx_resume_is_imported_from_all_its_text(core, ai, data_dir):
    resume_file = make_docx(
        ["Data analyst who turns messy spreadsheets into dashboards.", "EXPERIENCE", "Data Analyst, Bluebird Foods"],
        table=[["Languages", "Python, SQL"]],
        header="Casey Morgan · casey.morgan@example.com",
        footer="github.com/casey-morgan",
        text_box="Lakeside · 555-0199",
    )

    draft = core.import_file("Casey Morgan resume.DOCX", resume_file)

    assert draft.contact.name == "Casey Morgan"
    [text] = ai.calls
    lines = text.splitlines()
    assert lines[0] == "Casey Morgan · casey.morgan@example.com"
    assert "Data analyst who turns messy spreadsheets into dashboards." in lines
    assert "Data Analyst, Bluebird Foods" in lines
    assert any("Languages" in line and "Python, SQL" in line for line in lines)
    assert lines.count("Lakeside · 555-0199") == 1
    assert "github.com/casey-morgan" in lines
    assert core.load_import_draft() == draft
    assert sorted(p.name for p in data_dir.iterdir()) == ["career-record.json", "import-draft.json"]


def test_a_pdf_resume_is_imported_from_its_text(core, ai, data_dir):
    resume_file = make_pdf(["Casey Morgan", "Data Analyst, Bluebird Foods (2022 - present)", "Built a sales dashboard"])

    draft = core.import_file("resume.pdf", resume_file)

    assert draft.sections[0].positions[0].organization == "Bluebird Foods"
    [text] = ai.calls
    assert "Casey Morgan" in text
    assert "Data Analyst, Bluebird Foods (2022 - present)" in text
    assert "Built a sales dashboard" in text
    assert sorted(p.name for p in data_dir.iterdir()) == ["career-record.json", "import-draft.json"]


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


@pytest.mark.parametrize("content", [make_pdf(["Casey Morgan"]), b"this is not really a PDF"])
def test_a_file_import_is_refused_when_the_career_record_has_content(core, ai, write_record, jordan, content):
    write_record(jordan)

    with pytest.raises(CoreError, match="only fills an empty Career Record"):
        core.import_file("resume.pdf", content)

    assert ai.calls == []


def test_an_incomplete_extraction_hands_back_the_files_text_to_correct_and_paste(data_dir):
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=FakeAI({"sections": [{"name": "Experience", "positions": [{}]}]}))

    with pytest.raises(InvalidDraft, match="text read from resume.pdf") as error:
        core.import_file("resume.pdf", make_pdf(["Casey Morgan", "Bluebird Foods"]))

    assert error.value.problems
    assert error.value.text == "Casey Morgan\nBluebird Foods"
    assert not (data_dir / "import-draft.json").exists()
