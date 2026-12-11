"""Ordering a Resume's Sections and Highlights, and its word count, through the application core."""

import io
import json

import pytest
from docx import Document

from resumebuilder.core import CoreError

TRIAGE_BOT = "Cut ticket response time by 40% by building a triage bot"
REPORTS = "Wrote Python scripts to automate weekly reports"


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


@pytest.fixture
def full_resume(jordan_core):
    """A Resume with both of Jordan's Positions ticked: Experience first, then Education."""
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_position_included(resume_id, "pos-degree", True)
    return resume_id


def docx_paragraphs(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs if p.text.strip()]


def section_names(core, resume_id) -> list[str]:
    return [s.name for s in core.load_resume(resume_id).resume.sections]


def test_sections_can_be_moved_and_the_docx_follows(jordan_core, full_resume):
    jordan_core.move_section(full_resume, "education", -1)

    assert section_names(jordan_core, full_resume) == ["Education", "Experience"]
    paragraphs = docx_paragraphs(jordan_core.generate_docx(full_resume).content)
    assert paragraphs.index("EDUCATION") < paragraphs.index("EXPERIENCE")


def test_moved_sections_stay_put_when_more_items_are_ticked(jordan_core, full_resume):
    jordan_core.move_section(full_resume, "education", -1)

    jordan_core.set_skill_included(full_resume, "sk-python", True)
    jordan_core.set_highlight_included(full_resume, "hl-reports", False)

    assert section_names(jordan_core, full_resume) == ["Education", "Experience"]


def test_positions_appear_newest_first_whatever_order_they_were_ticked_in(core, write_record, jordan):
    experience = jordan["sections"][0]["positions"]
    experience.insert(0, {
        "id": "pos-intern", "organization": "Contoso", "title": "IT Intern",
        "start": "2019-06", "end": "2020-08", "highlights": [],
    })
    experience.append({
        "id": "pos-helpdesk", "organization": "Fabrikam", "title": "Help Desk Technician",
        "start": "2020-09", "end": "2021-02", "highlights": [],
    })
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    for position_id in ["pos-intern", "pos-northwind", "pos-helpdesk"]:
        core.set_position_included(resume_id, position_id, True)

    experience_section = core.load_resume(resume_id).resume.sections[0]
    assert [p.id for p in experience_section.positions] == ["pos-northwind", "pos-helpdesk", "pos-intern"]


def test_highlights_can_be_moved_within_their_position_and_the_docx_follows(jordan_core, full_resume):
    jordan_core.move_highlight(full_resume, "hl-reports", -1)

    position = jordan_core.load_resume(full_resume).resume.find_position("pos-northwind")
    assert [h.text for h in position.highlights] == [REPORTS, TRIAGE_BOT]
    paragraphs = docx_paragraphs(jordan_core.generate_docx(full_resume).content)
    assert paragraphs.index(REPORTS) < paragraphs.index(TRIAGE_BOT)


def test_a_reticked_highlight_returns_to_its_career_record_place_without_undoing_moves(core, write_record, jordan):
    jordan["sections"][0]["positions"][0]["highlights"].append({"id": "hl-onboarding", "text": "Ran onboarding"})
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.move_highlight(resume_id, "hl-onboarding", -2)  # onboarding, triage bot, reports
    core.set_highlight_included(resume_id, "hl-reports", False)

    core.set_highlight_included(resume_id, "hl-reports", True)

    position = core.load_resume(resume_id).resume.find_position("pos-northwind")
    assert [h.id for h in position.highlights] == ["hl-onboarding", "hl-triage-bot", "hl-reports"]


def test_moving_stops_at_either_end(jordan_core, full_resume):
    jordan_core.move_section(full_resume, "experience", -1)
    jordan_core.move_highlight(full_resume, "hl-reports", 5)

    assert section_names(jordan_core, full_resume) == ["Experience", "Education"]
    position = jordan_core.load_resume(full_resume).resume.find_position("pos-northwind")
    assert [h.id for h in position.highlights] == ["hl-triage-bot", "hl-reports"]


def test_moving_something_the_resume_does_not_include_is_refused(jordan_core, full_resume):
    jordan_core.set_highlight_included(full_resume, "hl-reports", False)

    with pytest.raises(CoreError, match="hl-reports"):
        jordan_core.move_highlight(full_resume, "hl-reports", -1)
    with pytest.raises(CoreError, match="projects"):
        jordan_core.move_section(full_resume, "projects", -1)


def test_reordering_one_resume_leaves_other_resumes_and_the_career_record_alone(
    jordan_core, full_resume, data_dir, jordan
):
    other = jordan_core.create_resume("Other")
    jordan_core.set_position_included(other, "pos-northwind", True)
    jordan_core.set_position_included(other, "pos-degree", True)

    jordan_core.move_section(full_resume, "education", -1)
    jordan_core.move_highlight(full_resume, "hl-reports", -1)

    assert section_names(jordan_core, other) == ["Experience", "Education"]
    other_position = jordan_core.load_resume(other).resume.find_position("pos-northwind")
    assert [h.id for h in other_position.highlights] == ["hl-triage-bot", "hl-reports"]
    assert json.loads((data_dir / "career-record.json").read_text(encoding="utf-8")) == jordan


# --- Word count ----------------------------------------------------------------


def test_word_count_covers_the_included_text_against_a_default_target(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_summary(resume_id, "Support engineer who automates.")  # 4
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    # Experience (1) + Support Engineer (2) + Northwind Logistics (2) + highlights (11 + 7)
    jordan_core.set_skill_included(resume_id, "sk-python", True)  # Languages (1) + Python (1)

    length = jordan_core.length(resume_id)

    assert length.words == 4 + 1 + 2 + 2 + 11 + 7 + 1 + 1
    assert length.target == 550


def test_word_target_can_be_set_per_resume(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    other = jordan_core.create_resume("Other")

    jordan_core.set_word_target(resume_id, 600)

    assert jordan_core.length(resume_id).target == 600
    assert jordan_core.length(other).target == 550


def test_a_resume_saved_with_the_old_default_target_keeps_it(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    path = data_dir / "resumes" / f"{resume_id}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["word_target"] = 450  # saved before the default became 550
    path.write_text(json.dumps(saved), encoding="utf-8")

    jordan_core.generate_docx(resume_id)

    assert jordan_core.length(resume_id).target == 450
    assert json.loads(path.read_text(encoding="utf-8"))["word_target"] == 450


def test_a_resume_saved_without_a_target_gets_the_default(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    path = data_dir / "resumes" / f"{resume_id}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["word_target"]
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert jordan_core.length(resume_id).target == 550


@pytest.mark.parametrize("target", [0, -10])
def test_word_target_must_be_positive(jordan_core, target):
    resume_id = jordan_core.create_resume("Acme")

    with pytest.raises(CoreError, match="target"):
        jordan_core.set_word_target(resume_id, target)


def test_a_year_only_end_date_counts_as_the_end_of_that_year(core, write_record, jordan):
    education = jordan["sections"][1]["positions"]
    education.append({
        "id": "pos-cert", "organization": "Online", "title": "SQL Certificate",
        "start": "2020-01", "end": "2020-03", "highlights": [],
    })
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    core.set_position_included(resume_id, "pos-cert", True)
    core.set_position_included(resume_id, "pos-degree", True)  # ends "2020", so December 2020

    positions = core.load_resume(resume_id).resume.sections[0].positions
    assert [p.id for p in positions] == ["pos-degree", "pos-cert"]


def test_resumes_saved_out_of_date_order_come_back_newest_first(core, write_record, jordan, data_dir):
    jordan["sections"][0]["positions"].append({
        "id": "pos-intern", "organization": "Contoso", "title": "IT Intern",
        "start": "2019-06", "end": "2020-08", "highlights": [],
    })
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.set_position_included(resume_id, "pos-intern", True)
    path = data_dir / "resumes" / f"{resume_id}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["sections"][0]["positions"].reverse()  # as a hand edit, or an older version of the app, might leave it
    path.write_text(json.dumps(saved), encoding="utf-8")

    positions = core.load_resume(resume_id).resume.sections[0].positions
    assert [p.id for p in positions] == ["pos-northwind", "pos-intern"]
    paragraphs = docx_paragraphs(core.generate_docx(resume_id).content)
    assert paragraphs.index("Support Engineer - Northwind Logistics\tMar 2021 – Present") < paragraphs.index(
        "IT Intern - Contoso\tJun 2019 – Aug 2020"
    )
