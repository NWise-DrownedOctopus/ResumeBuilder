"""The Preview: built from the same document content as the .docx, so it follows inclusion, order and rewording."""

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
def resume_id(jordan_core):
    return jordan_core.create_resume("Acme")


def docx_paragraphs(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs if p.text.strip()]


def position_lines(content: dict) -> list[tuple[str, str]]:
    return [(s["name"], p["title"]) for s in content["sections"] for p in s["positions"]]


def highlights(content: dict) -> list[str]:
    return [h for s in content["sections"] for p in s["positions"] for h in p["highlights"]]


def test_a_new_resume_shows_the_contact_details_and_summary_and_nothing_else(jordan_core, resume_id):
    content = jordan_core.document_content(resume_id)

    assert content["contact"]["name"] == "Jordan Avery"
    assert content["contact"]["links"][0]["text"] == "example.com/jordan"
    assert content["summary"] == "Support engineer who automates the boring parts."
    assert content["sections"] == []
    assert content["skill_groups"] == []


def test_it_follows_what_is_included_like_the_docx(jordan_core, resume_id):
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_highlight_included(resume_id, "hl-reports", False)
    jordan_core.set_skill_included(resume_id, "sk-sql", True)

    content = jordan_core.document_content(resume_id)
    assert position_lines(content) == [("Experience", "Support Engineer")]
    assert highlights(content) == [TRIAGE_BOT]
    assert content["skill_groups"] == [{"name": "Languages", "skills": "SQL"}]
    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)
    assert TRIAGE_BOT in paragraphs and REPORTS not in paragraphs
    assert "Languages: SQL" in paragraphs

    jordan_core.set_position_included(resume_id, "pos-northwind", False)

    assert jordan_core.document_content(resume_id)["sections"] == []


def test_it_follows_the_order_of_sections_and_highlights_like_the_docx(jordan_core, resume_id):
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_position_included(resume_id, "pos-degree", True)

    jordan_core.move_section(resume_id, "education", -1)
    jordan_core.move_highlight(resume_id, "hl-reports", -1)

    content = jordan_core.document_content(resume_id)
    assert [s["name"] for s in content["sections"]] == ["Education", "Experience"]
    assert highlights(content) == [REPORTS, TRIAGE_BOT]
    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)
    assert paragraphs.index("EDUCATION") < paragraphs.index("EXPERIENCE")
    assert paragraphs.index(REPORTS) < paragraphs.index(TRIAGE_BOT)


def test_it_shows_this_resumes_rewording_and_summary_like_the_docx(jordan_core, resume_id):
    jordan_core.set_position_included(resume_id, "pos-northwind", True)

    jordan_core.reword_highlight(resume_id, "hl-triage-bot", "Built a triage bot that cut response time by 40%")
    jordan_core.set_summary(resume_id, "Support engineer for logistics teams.")

    content = jordan_core.document_content(resume_id)
    assert highlights(content) == ["Built a triage bot that cut response time by 40%", REPORTS]
    assert content["summary"] == "Support engineer for logistics teams."
    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)
    assert "Built a triage bot that cut response time by 40%" in paragraphs
    assert "Support engineer for logistics teams." in paragraphs


def test_a_waiting_reword_suggestion_is_not_shown_until_accepted(jordan_core, resume_id, data_dir):
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    path = data_dir / "resumes" / f"{resume_id}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["sections"][0]["positions"][0]["highlights"][0]["suggested_text"] = "A suggestion still waiting"
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert highlights(jordan_core.document_content(resume_id)) == [TRIAGE_BOT, REPORTS]


def test_dates_are_shown_as_the_docx_shows_them(jordan_core, resume_id):
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_position_included(resume_id, "pos-degree", True)

    dates = [p["dates"] for s in jordan_core.document_content(resume_id)["sections"] for p in s["positions"]]

    assert dates == ["03/21 – Present", "2018 – 2020"]


def test_there_is_no_content_while_the_career_record_has_problems(jordan_core, resume_id, write_record):
    write_record("{ not json")

    with pytest.raises(CoreError, match="Career Record has problems"):
        jordan_core.document_content(resume_id)


def test_it_follows_each_change_to_the_summary_down_to_none(jordan_core, resume_id):
    for summary in ["Support engineer for logistics teams.", "Automation-minded support engineer.", ""]:
        jordan_core.set_summary(resume_id, summary)

        assert jordan_core.document_content(resume_id)["summary"] == summary


def test_a_position_with_no_organization_shows_just_its_title_in_the_docx(core, write_record, jordan):
    for section in jordan["sections"]:
        for position in section["positions"]:
            position["organization"] = ""
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.set_position_included(resume_id, "pos-degree", True)

    lines = docx_paragraphs(core.generate_docx(resume_id).content)

    assert "Support Engineer\t03/21 – Present" in lines
    assert "A.S. Computer Science\t2018 – 2020" in lines
    assert not [line for line in lines if " - " in line or line.startswith("- ")]
