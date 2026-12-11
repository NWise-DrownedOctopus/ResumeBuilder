"""A Position's tech stack and link, and its optional organization: from the Career Record to the Resume's .docx."""

import io
import json

import pytest
from docx import Document

from resumebuilder import ai
from resumebuilder.config import TEMPLATE_PATH
from resumebuilder.core import ResumeBuilder
import import_fake_ai
import interview_fake_ai
from interview_fake_ai import says

HABITS_URL = "https://github.example.com/javery/habits"


def habit_tracker(**changes) -> dict:
    """A personal project with no organization, a tech stack and a link."""
    return {
        "id": "pos-habits", "organization": "", "title": "Habit Tracker", "start": "2023", "end": "2023",
        "tech_stack": "Python, Flask", "link": {"label": "GitHub", "url": HABITS_URL},
        "highlights": [{"id": "hl-habits", "text": "Built a habit tracker used by 40 friends"}],
    } | changes


@pytest.fixture
def with_project(write_record, jordan):
    """Write Jordan's Career Record with one project Position; returns the written data, for later edits."""

    def write(**changes) -> dict:
        jordan["sections"][2]["positions"] = [habit_tracker(**changes)]
        write_record(jordan)
        return jordan

    return write


# --- The Career Record -------------------------------------------------------


def test_a_position_with_a_tech_stack_a_link_and_no_organization_loads(core, with_project):
    with_project()

    result = core.load_career_record()

    assert result.problems == []
    position = result.record.sections[2].positions[0]
    assert (position.organization, position.tech_stack) == ("", "Python, Flask")
    assert (position.link.label, position.link.url) == ("GitHub", HABITS_URL)


def test_a_position_without_a_tech_stack_or_link_still_loads(core, write_record, jordan):
    write_record(jordan)

    position = core.load_career_record().record.sections[0].positions[0]

    assert (position.tech_stack, position.link) == ("", None)


def test_a_link_without_a_url_is_reported_in_plain_language(core, with_project):
    with_project(link={"label": "GitHub"})

    assert core.load_career_record().problems == [
        'Section "Projects" › Position "Habit Tracker": link URL is missing'
    ]


# --- The Resume's frozen copy and change flags ---------------------------------


def saved_resume(data_dir, resume_id) -> dict:
    return json.loads((data_dir / "resumes" / f"{resume_id}.json").read_text(encoding="utf-8"))


def test_ticking_a_position_copies_its_tech_stack_and_link(core, with_project, data_dir):
    with_project()
    resume_id = core.create_resume("Acme")

    core.set_position_included(resume_id, "pos-habits", True)

    copy = saved_resume(data_dir, resume_id)["sections"][0]["positions"][0]
    assert (copy["organization"], copy["tech_stack"]) == ("", "Python, Flask")
    assert copy["link"] == {"label": "GitHub", "url": HABITS_URL}
    assert core.change_flags(resume_id) == []


def test_a_position_without_a_tech_stack_or_link_is_saved_without_them(core, write_record, jordan, data_dir):
    write_record(jordan)
    resume_id = core.create_resume("Acme")

    core.set_position_included(resume_id, "pos-northwind", True)

    copy = saved_resume(data_dir, resume_id)["sections"][0]["positions"][0]
    assert "tech_stack" not in copy and "link" not in copy
    assert "tech_stack" not in copy["source"] and "link" not in copy["source"]


@pytest.mark.parametrize(
    "change", [{"tech_stack": "Python, Flask, SQLite"}, {"link": {"label": "Code", "url": HABITS_URL + "-v2"}}]
)
def test_changing_the_tech_stack_or_link_raises_a_flag_and_accepting_takes_it(core, with_project, data_dir, change):
    with_project()
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-habits", True)
    with_project(**change)

    [flag] = core.change_flags(resume_id)
    assert (flag.item_id, flag.status) == ("pos-habits", "changed")
    core.accept_change(resume_id, "pos-habits")

    copy = saved_resume(data_dir, resume_id)["sections"][0]["positions"][0]
    assert {key: copy[key] for key in change} == change
    assert core.change_flags(resume_id) == []


def test_a_resume_saved_before_tech_stacks_flags_one_added_since(core, write_record, jordan, data_dir):
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    jordan["sections"][0]["positions"][0]["tech_stack"] = "Python"
    write_record(jordan)

    assert [flag.item_id for flag in core.change_flags(resume_id)] == ["pos-northwind"]


# --- The .docx ---------------------------------------------------------------


def generated_paragraphs(core, resume_id) -> list:
    document = Document(io.BytesIO(core.generate_docx(resume_id).content))
    return [p for p in document.paragraphs if p.text.strip()]


def project_line(core, with_project, **changes):
    """The generated .docx's paragraph for the Habit Tracker, alone on a Resume."""
    with_project(**changes)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-habits", True)
    paragraphs = generated_paragraphs(core, resume_id)
    assert [p.text for p in paragraphs[-3:]][::2] == ["PROJECTS", "Built a habit tracker used by 40 friends"]
    return paragraphs[-2]


def test_a_project_shows_its_title_and_link_then_its_tech_stack_in_italics(core, with_project):
    line = project_line(core, with_project)

    assert line.text == "Habit Tracker | github.example.com/javery/habits\tPython, Flask"
    assert [(link.text, link.url) for link in line.hyperlinks] == [("github.example.com/javery/habits", HABITS_URL)]
    tech_stack = next(run for run in line.runs if "Python, Flask" in run.text)
    assert tech_stack.italic


def test_a_project_without_a_tech_stack_shows_its_dates(core, with_project):
    assert project_line(core, with_project, tech_stack="").text == (
        "Habit Tracker | github.example.com/javery/habits\t2023"
    )


def test_a_project_with_an_organization_shows_it_before_the_link(core, with_project):
    assert project_line(core, with_project, organization="Hack Club").text == (
        "Habit Tracker | Hack Club | github.example.com/javery/habits\tPython, Flask"
    )


def test_a_project_with_neither_organization_nor_link_shows_just_its_title(core, with_project):
    assert project_line(core, with_project, link=None, tech_stack="").text == "Habit Tracker\t2023"


def test_an_experience_position_keeps_its_layout_whatever_its_tech_stack_or_link(core, write_record, jordan):
    northwind = jordan["sections"][0]["positions"][0]
    northwind |= {"tech_stack": "Python", "link": {"label": "Site", "url": "https://northwind.example.com"}}
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)

    texts = [p.text for p in generated_paragraphs(core, resume_id)]

    assert "Support Engineer - Northwind Logistics\t03/21 – Present" in texts
    assert not any("Python" == t.split("\t")[-1] or "northwind.example.com" in t for t in texts)


# --- Match and the word count --------------------------------------------------


class FakeAnthropic:
    """Stands in for the Anthropic SDK's client: keeps each request, and answers with a Match that picks nothing."""

    requests = []

    def __init__(self, **_):
        self.beta = self

    @property
    def messages(self):
        return self

    def create(self, **request):
        FakeAnthropic.requests.append(request)
        text = json.dumps({"positions": [], "highlights": [], "skills": []})
        block = type("Block", (), {"type": "text", "text": text})
        return type("Response", (), {"stop_reason": "end_turn", "content": [block]})


def test_match_shows_the_ai_each_positions_tech_stack_and_link(with_project, data_dir, tmp_path, monkeypatch):
    with_project()
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=test-key", encoding="utf-8")
    monkeypatch.setattr(ai.anthropic, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(FakeAnthropic, "requests", [])
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai.ClaudeAI(env_file))
    resume_id = core.create_resume("Acme", "Python web developer")

    core.match(resume_id)

    [request] = FakeAnthropic.requests
    prompt = request["messages"][0]["content"]
    career_record = json.loads(prompt.split("<career_record>")[1].split("</career_record>")[0])
    project = career_record["sections"][-1]["positions"][0]
    assert (project["tech_stack"], project["link"]) == ("Python, Flask", {"label": "GitHub", "url": HABITS_URL})


def test_the_word_count_includes_the_tech_stack_but_not_the_link(core, with_project):
    with_project(tech_stack="")
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-habits", True)
    without = core.length(resume_id).words
    with_project()

    core.accept_change(resume_id, "pos-habits")

    assert core.length(resume_id).words == without + 2  # "Python," and "Flask"


# --- Import and the Career Interview -----------------------------------------


def extracted_project(**fields) -> dict:
    """A project as the AI extracts or drafts it, without IDs."""
    return {
        "organization": "", "title": "Habit Tracker", "start": "2023", "end": "2023",
        "tech_stack": "Python, Flask", "link": {"label": "GitHub", "url": HABITS_URL},
        "highlights": ["Built a habit tracker used by 40 friends"],
    } | fields


def saved_projects(data_dir) -> list[dict]:
    record = json.loads((data_dir / "career-record.json").read_text(encoding="utf-8"))
    return next(s for s in record["sections"] if s["name"] == "Projects")["positions"]


def without_ids(position: dict) -> dict:
    return {key: value for key, value in position.items() if key not in ("id", "highlights")}


def test_an_imported_project_keeps_its_tech_stack_and_link(data_dir):
    extraction = {
        "contact": {"name": "Casey Morgan", "email": "", "phone": "", "location": "", "links": []},
        "summary": "",
        "sections": [
            {"name": "Projects", "positions": [extracted_project(), extracted_project(title="Chess Bot", link=None)]}
        ],
        "skill_groups": [],
    }
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=import_fake_ai.FakeAI(extraction))
    core.import_text("Casey Morgan\nPROJECTS\nHabit Tracker ...")

    core.accept_import()

    assert [without_ids(p) for p in saved_projects(data_dir)] == [
        {"organization": "", "title": "Habit Tracker", "start": "2023", "end": "2023",
         "tech_stack": "Python, Flask", "link": {"label": "GitHub", "url": HABITS_URL}},
        {"organization": "", "title": "Chess Bot", "start": "2023", "end": "2023", "tech_stack": "Python, Flask"},
    ]


def test_an_interview_drafts_a_project_with_its_tech_stack_and_link(data_dir):
    ai = interview_fake_ai.FakeAI(
        says("What's the project called?"),
        says("Here it is. Does it look right?", {"kind": "position", "section": "Projects", **extracted_project()}),
        says("Saved. Any other projects?"),
    )
    core = ResumeBuilder(data_dir, TEMPLATE_PATH, ai=ai)
    core.start_interview()
    proposal = core.answer_interview("A habit tracker in Python and Flask, on GitHub").proposal

    assert proposal.label == "Position Habit Tracker (Projects)"
    core.approve_proposal()

    assert [without_ids(p) for p in saved_projects(data_dir)] == [
        {"organization": "", "title": "Habit Tracker", "start": "2023", "end": "2023",
         "tech_stack": "Python, Flask", "link": {"label": "GitHub", "url": HABITS_URL}},
    ]
    assert saved_projects(data_dir)[0]["id"] == "pos-habit-tracker"
