"""Creating a Resume, ticking what it includes, and generating its .docx, through the application core."""

import io
import json

import pytest
from docx import Document

from resumebuilder.core import CoreError, ResumeBuilder

TRIAGE_BOT = "Cut ticket response time by 40% by building a triage bot"
REPORTS = "Wrote Python scripts to automate weekly reports"


@pytest.fixture
def jordan_core(core, write_record, jordan):
    write_record(jordan)
    return core


def resume_json(data_dir, resume_id) -> dict:
    return json.loads((data_dir / "resumes" / f"{resume_id}.json").read_text(encoding="utf-8"))


def docx_paragraphs(content: bytes) -> list[str]:
    return [p.text for p in Document(io.BytesIO(content)).paragraphs if p.text.strip()]


# --- Creating ----------------------------------------------------------------


def test_new_resume_is_saved_with_its_job_posting_and_the_default_summary(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme Data Engineer", "  We need SQL and Python.  ")

    saved = resume_json(data_dir, resume_id)
    assert resume_id == "acme-data-engineer"
    assert saved["name"] == "Acme Data Engineer"
    assert saved["job_posting"] == "We need SQL and Python."
    assert saved["summary"] == "Support engineer who automates the boring parts."
    assert saved["sections"] == [] and saved["skill_groups"] == []


def test_resume_without_a_job_posting_is_allowed(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("General", "   ")

    assert resume_json(data_dir, resume_id)["job_posting"] is None


def test_resume_needs_a_name(jordan_core):
    with pytest.raises(CoreError, match="name"):
        jordan_core.create_resume("   ")


def test_resumes_with_the_same_name_get_separate_files(jordan_core):
    first = jordan_core.create_resume("Acme")
    second = jordan_core.create_resume("Acme")

    assert first != second
    assert [r.resume.name for r in jordan_core.list_resumes()] == ["Acme", "Acme"]


def test_resume_cannot_be_created_from_an_invalid_career_record(core, write_record):
    write_record("{ broken")

    with pytest.raises(CoreError, match="Career Record has problems"):
        core.create_resume("Acme")


def test_summary_and_job_posting_changes_are_saved(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")

    jordan_core.set_summary(resume_id, "Data-minded support engineer.")
    jordan_core.set_job_posting(resume_id, "Acme wants Python.")

    saved = resume_json(data_dir, resume_id)
    assert saved["summary"] == "Data-minded support engineer."
    assert saved["job_posting"] == "Acme wants Python."


def test_unknown_or_unsafe_resume_ids_are_refused(jordan_core):
    for bad in ["missing", "../career-record", "Acme"]:
        with pytest.raises(CoreError, match="no Resume"):
            jordan_core.load_resume(bad)


def test_invalid_resume_file_is_reported_and_never_modified(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    path = data_dir / "resumes" / f"{resume_id}.json"
    path.write_text('{"name": ""}', encoding="utf-8")

    result = jordan_core.load_resume(resume_id)
    with pytest.raises(CoreError, match="has problems"):
        jordan_core.set_summary(resume_id, "x")

    assert result.problems == ["Resume: name must not be empty"]
    assert path.read_text(encoding="utf-8") == '{"name": ""}'


# --- Ticking -----------------------------------------------------------------


def test_ticking_a_position_includes_frozen_copies_of_it_and_its_highlights(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")

    jordan_core.set_position_included(resume_id, "pos-northwind", True)

    section = resume_json(data_dir, resume_id)["sections"][0]
    position = section["positions"][0]
    assert section["id"] == "experience" and section["source_name"] == "Experience"
    assert position["id"] == "pos-northwind"
    assert position["title"] == "Support Engineer"
    assert position["source"] == {
        "organization": "Northwind Logistics",
        "title": "Support Engineer",
        "start": "2021-03",
        "end": None,
    }
    assert position["highlights"] == [
        {"id": "hl-triage-bot", "text": TRIAGE_BOT, "source_text": TRIAGE_BOT},
        {"id": "hl-reports", "text": REPORTS, "source_text": REPORTS},
    ]


def test_frozen_copy_does_not_follow_later_career_record_edits(jordan_core, write_record, jordan, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)

    jordan["sections"][0]["positions"][0]["highlights"][0]["text"] = "Cut response time by 45%"
    write_record(jordan)

    highlight = resume_json(data_dir, resume_id)["sections"][0]["positions"][0]["highlights"][0]
    assert highlight["text"] == TRIAGE_BOT and highlight["source_text"] == TRIAGE_BOT


def test_unticking_highlights_and_positions(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)

    jordan_core.set_highlight_included(resume_id, "hl-triage-bot", False)
    highlights = resume_json(data_dir, resume_id)["sections"][0]["positions"][0]["highlights"]
    assert [h["id"] for h in highlights] == ["hl-reports"]

    jordan_core.set_position_included(resume_id, "pos-northwind", False)
    assert resume_json(data_dir, resume_id)["sections"] == []


def test_highlights_need_their_position_ticked_first(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    with pytest.raises(CoreError, match='Tick the Position "Support Engineer at Northwind Logistics"'):
        jordan_core.set_highlight_included(resume_id, "hl-reports", True)


def test_items_stay_in_career_record_order_whatever_order_they_are_ticked(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-degree", True)
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_highlight_included(resume_id, "hl-triage-bot", False)
    jordan_core.set_highlight_included(resume_id, "hl-triage-bot", True)
    jordan_core.set_skill_included(resume_id, "sk-sql", True)
    jordan_core.set_skill_included(resume_id, "sk-python", True)

    saved = resume_json(data_dir, resume_id)
    assert [s["id"] for s in saved["sections"]] == ["experience", "education"]
    assert [h["id"] for h in saved["sections"][0]["positions"][0]["highlights"]] == ["hl-triage-bot", "hl-reports"]
    assert [s["id"] for s in saved["skill_groups"][0]["skills"]] == ["sk-python", "sk-sql"]


def test_ticking_skills_includes_their_skill_group(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")

    jordan_core.set_skill_included(resume_id, "sk-sql", True)
    group = resume_json(data_dir, resume_id)["skill_groups"][0]
    assert group["name"] == "Languages"
    assert group["skills"] == [{"id": "sk-sql", "name": "SQL", "source_name": "SQL"}]

    jordan_core.set_skill_included(resume_id, "sk-sql", False)
    assert resume_json(data_dir, resume_id)["skill_groups"] == []


def test_ticking_twice_changes_nothing(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_highlight_included(resume_id, "hl-reports", False)

    jordan_core.set_position_included(resume_id, "pos-northwind", True)

    highlights = resume_json(data_dir, resume_id)["sections"][0]["positions"][0]["highlights"]
    assert [h["id"] for h in highlights] == ["hl-triage-bot"]


def test_ticking_items_not_in_the_career_record_is_refused(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    with pytest.raises(CoreError, match='no Position with ID "nope"'):
        jordan_core.set_position_included(resume_id, "nope", True)
    with pytest.raises(CoreError, match='no Highlight with ID "nope"'):
        jordan_core.set_highlight_included(resume_id, "nope", True)
    with pytest.raises(CoreError, match='no Skill with ID "nope"'):
        jordan_core.set_skill_included(resume_id, "nope", True)


# --- Generating the .docx ----------------------------------------------------


def test_docx_contains_exactly_what_was_ticked_in_order(jordan_core):
    resume_id = jordan_core.create_resume("Acme Data Engineer")
    jordan_core.set_position_included(resume_id, "pos-northwind", True)
    jordan_core.set_highlight_included(resume_id, "hl-triage-bot", False)
    jordan_core.set_skill_included(resume_id, "sk-python", True)

    generated = jordan_core.generate_docx(resume_id)

    assert generated.filename == "Acme Data Engineer.docx"
    assert docx_paragraphs(generated.content) == [
        "Jordan Avery",
        "jordan.avery@example.com | example.com/jordan | 555-0142 | Springfield",
        "Support engineer who automates the boring parts.",
        "EXPERIENCE",
        "Support Engineer - Northwind Logistics\t03/21 – Present",
        REPORTS,
        "TECHNICAL SKILLS",
        "Languages: Python",
    ]


def contact_hyperlinks(content: bytes) -> list[tuple[str, str]]:
    contact_paragraph = Document(io.BytesIO(content)).paragraphs[1]
    return [(link.text, link.url) for link in contact_paragraph.hyperlinks]


def test_docx_contact_links_are_clickable_and_shown_without_https(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    content = jordan_core.generate_docx(resume_id).content

    assert contact_hyperlinks(content) == [("example.com/jordan", "https://example.com/jordan")]
    assert docx_paragraphs(content)[1] == "jordan.avery@example.com | example.com/jordan | 555-0142 | Springfield"


def test_docx_contact_links_keep_the_template_font_and_look_like_links(jordan_core):
    resume_id = jordan_core.create_resume("Acme")

    contact_paragraph = Document(io.BytesIO(jordan_core.generate_docx(resume_id).content)).paragraphs[1]

    font = contact_paragraph.hyperlinks[0].runs[0].font
    assert (font.size.pt, str(font.color.rgb), font.underline) == (8.5, "1155CC", True)
    assert {run.font.size.pt for run in contact_paragraph.runs} == {8.5}


def test_docx_contact_link_saved_without_https_still_opens_the_web_page(core, write_record, jordan):
    jordan["contact"]["links"] = [{"label": "", "url": "social.example.net/in/javery"}]
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    content = core.generate_docx(resume_id).content

    assert contact_hyperlinks(content) == [("social.example.net/in/javery", "https://social.example.net/in/javery")]


def test_docx_links_only_whole_contact_links_not_text_that_contains_one(core, write_record, jordan):
    jordan["contact"]["email"] = "jordan@example.com"
    jordan["contact"]["links"] = [{"label": "", "url": "https://example.com"}]
    jordan["summary"] = "Built example.com/tools and runs example.com."
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    paragraphs = Document(io.BytesIO(core.generate_docx(resume_id).content)).paragraphs

    assert [(link.text, link.url) for link in paragraphs[1].hyperlinks] == [("example.com", "https://example.com")]
    assert [link.text for link in paragraphs[2].hyperlinks] == ["example.com"]
    assert paragraphs[2].text == "Built example.com/tools and runs example.com."


def test_any_template_showing_a_contact_link_gets_it_clickable(core, write_record, jordan, data_dir, tmp_path):
    jordan["contact"]["links"].append({"label": "Code", "url": "http://code.example.org/javery"})
    write_record(jordan)
    template = tmp_path / "links.docx"
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "{{ contact.name }} {{ contact.links[1].text }}"
    doc.add_paragraph('{{ contact.links | map(attribute="url") | join(" / ") }}')
    doc.add_paragraph("{{ summary }}{{ sections }}{{ skill_groups }}")
    doc.save(template)
    resume_id = core.create_resume("Acme")

    generated = Document(io.BytesIO(ResumeBuilder(data_dir, template).generate_docx(resume_id).content))

    body_links = generated.paragraphs[0]
    assert body_links.text == "https://example.com/jordan / http://code.example.org/javery"
    assert [(link.text, link.url) for link in body_links.hyperlinks] == [
        ("https://example.com/jordan", "https://example.com/jordan"),
        ("http://code.example.org/javery", "http://code.example.org/javery"),
    ]
    header_links = generated.sections[0].header.paragraphs[0].hyperlinks
    assert [(link.text, link.url) for link in header_links] == [
        ("code.example.org/javery", "http://code.example.org/javery")
    ]


def test_docx_lays_out_education_as_institution_and_degree_then_dates(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-degree", True)

    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)

    assert paragraphs[-2:] == ["EDUCATION", "Riverside Community College - A.S. Computer Science\t2018 – 2020"]


def test_docx_lays_out_projects_as_name_and_organization_then_dates(core, write_record, jordan):
    jordan["sections"][2]["positions"].append({
        "id": "pos-tracker", "organization": "Personal", "title": "Habit Tracker", "start": "2023", "end": "2023",
        "highlights": [{"id": "hl-tracker", "text": "Built a habit tracker in Flask"}],
    })
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-tracker", True)

    paragraphs = docx_paragraphs(core.generate_docx(resume_id).content)

    assert paragraphs[-3:] == ["PROJECTS", "Habit Tracker | Personal\t2023", "Built a habit tracker in Flask"]


def test_docx_shows_a_position_within_one_month_as_that_month_alone(core, write_record, jordan):
    jordan["sections"][2]["positions"].append({
        "id": "pos-jam", "organization": "Game Jam", "title": "Puzzle Game", "start": "2026-06", "end": "2026-06",
        "highlights": [],
    })
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-jam", True)

    paragraphs = docx_paragraphs(core.generate_docx(resume_id).content)

    assert paragraphs[-2:] == ["PROJECTS", "Puzzle Game | Game Jam\t06/26"]


def test_a_saved_resume_with_mixed_date_precision_still_generates(jordan_core, data_dir):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_position_included(resume_id, "pos-degree", True)
    path = data_dir / "resumes" / f"{resume_id}.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["sections"][0]["positions"][0]["end"] = "2020-06"  # the frozen copy keeps whatever it was given
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert jordan_core.load_resume(resume_id).ok
    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)

    assert paragraphs[-1] == "Riverside Community College - A.S. Computer Science\t2018 – 06/20"


def test_docx_uses_the_resume_summary_and_hides_an_empty_one(jordan_core):
    resume_id = jordan_core.create_resume("Acme")
    jordan_core.set_summary(resume_id, "")

    paragraphs = docx_paragraphs(jordan_core.generate_docx(resume_id).content)

    assert paragraphs == ["Jordan Avery", "jordan.avery@example.com | example.com/jordan | 555-0142 | Springfield"]


def test_docx_keeps_special_characters(jordan_core):
    resume_id = jordan_core.create_resume("R&D <Lab>")
    jordan_core.set_summary(resume_id, 'Led R&D for "Q<1>" releases')

    generated = jordan_core.generate_docx(resume_id)

    assert 'Led R&D for "Q<1>" releases' in docx_paragraphs(generated.content)
    assert generated.filename == "R&D Lab.docx"


def test_template_missing_placeholders_is_reported_by_name(jordan_core, data_dir, tmp_path):
    template = tmp_path / "partial.docx"
    doc = Document()
    doc.add_paragraph("{{ contact.name }}")
    doc.save(template)
    resume_id = jordan_core.create_resume("Acme")

    with pytest.raises(CoreError, match="missing these placeholders: sections, skill_groups, summary"):
        ResumeBuilder(data_dir, template).generate_docx(resume_id)


def test_missing_template_file_is_reported(jordan_core, data_dir, tmp_path):
    resume_id = jordan_core.create_resume("Acme")

    with pytest.raises(CoreError, match="template is missing"):
        ResumeBuilder(data_dir, tmp_path / "nowhere.docx").generate_docx(resume_id)
