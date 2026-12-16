"""Change flags: a Resume notices Career Record edits and deletions, and never changes silently."""

import io

import pytest
from docx import Document

from resumebuilder.core import CoreError

TRIAGE_BOT = "Cut ticket response time by 40% by building a triage bot"
TRIAGE_BOT_V2 = "Cut ticket response time by 45% by building a triage bot"


@pytest.fixture
def resume_id(core, write_record, jordan):
    """Jordan's Career Record, and a Resume including Northwind (both Highlights), the degree, and Python."""
    write_record(jordan)
    resume_id = core.create_resume("Acme")
    core.set_position_included(resume_id, "pos-northwind", True)
    core.set_position_included(resume_id, "pos-degree", True)
    core.set_skill_included(resume_id, "sk-python", True)
    return resume_id


@pytest.fixture
def edit_record(write_record, jordan):
    """Change the Career Record on disk, as editing the file by hand would."""

    def edit(change):
        change(jordan)
        write_record(jordan)

    return edit


def highlight(record, highlight_id):
    return next(
        h
        for s in record["sections"]
        for p in s["positions"]
        for h in p["highlights"]
        if h["id"] == highlight_id
    )


def test_a_deleted_position_is_one_flag_not_one_per_highlight(core, resume_id, edit_record):
    edit_record(lambda r: r["sections"][0]["positions"].clear())

    assert [(f.item_id, f.status) for f in core.change_flags(resume_id)] == [("pos-northwind", "deleted")]


def test_resume_without_career_record_changes_has_no_flags(core, resume_id):
    assert core.change_flags(resume_id) == []


def test_a_highlight_edited_in_the_career_record_is_flagged_as_changed(core, resume_id, edit_record):
    edit_record(lambda r: highlight(r, "hl-triage-bot").update(text=TRIAGE_BOT_V2))

    [flag] = core.change_flags(resume_id)

    assert (flag.item_id, flag.kind, flag.status) == ("hl-triage-bot", "Highlight", "changed")
    assert (flag.was, flag.now, flag.reworded) == (TRIAGE_BOT, TRIAGE_BOT_V2, False)


def test_every_kind_of_item_is_flagged_when_its_original_changes(core, resume_id, edit_record):
    def change(r):
        r["sections"][0]["name"] = "Work"
        r["sections"][1]["positions"][0]["end"] = "2021"
        r["skill_groups"][0]["name"] = "Programming"
        r["skill_groups"][0]["skills"][0]["name"] = "Python 3"

    edit_record(change)

    flags = {f.item_id: (f.kind, f.was, f.now) for f in core.change_flags(resume_id)}
    assert flags == {
        "experience": ("Section", "Experience", "Work"),
        "pos-degree": (
            "Position",
            "A.S. Computer Science, Riverside Community College (2018 – 2020)",
            "A.S. Computer Science, Riverside Community College (2018 – 2021)",
        ),
        "sg-languages": ("Skill Group", "Languages", "Programming"),
        "sk-python": ("Skill", "Python", "Python 3"),
    }


def test_deleted_originals_are_flagged_and_the_resume_still_generates_from_its_copies(core, resume_id, edit_record):
    def delete(r):
        r["sections"][0]["positions"][0]["highlights"].pop(0)  # the triage bot
        r["sections"][1]["positions"].clear()  # the degree

    edit_record(delete)

    flags = {(f.item_id, f.status) for f in core.change_flags(resume_id)}
    assert flags == {("hl-triage-bot", "deleted"), ("pos-degree", "deleted")}
    paragraphs = [p.text for p in Document(io.BytesIO(core.generate_docx(resume_id).content)).paragraphs]
    assert TRIAGE_BOT in paragraphs
    assert "Riverside Community College - A.S. Computer Science\t2018 – 2020" in paragraphs


def test_accepting_a_change_updates_the_copy_and_clears_the_flag(core, resume_id, edit_record):
    edit_record(lambda r: highlight(r, "hl-triage-bot").update(text=TRIAGE_BOT_V2))

    core.accept_change(resume_id, "hl-triage-bot")

    assert core.change_flags(resume_id) == []
    position = core.load_resume(resume_id).resume.find_position("pos-northwind")
    assert position.highlights[0].text == TRIAGE_BOT_V2


def test_accepting_a_changed_position_keeps_positions_newest_first(core, resume_id, edit_record):
    edit_record(lambda r: r["sections"][1]["positions"].append({
        "id": "pos-cert", "organization": "Online", "title": "SQL Certificate",
        "start": "2019-01", "end": "2019-06", "highlights": [],
    }))
    core.set_position_included(resume_id, "pos-cert", True)
    edit_record(lambda r: r["sections"][1]["positions"][1].update(start="2023-01", end="2023-06"))

    core.accept_change(resume_id, "pos-cert")

    education = core.load_resume(resume_id).resume.sections[1]
    assert [p.id for p in education.positions] == ["pos-cert", "pos-degree"]
    assert education.positions[0].start == "2023-01"


def test_accepting_a_deletion_removes_the_item_and_any_section_left_empty(core, resume_id, edit_record):
    edit_record(lambda r: r["sections"][1]["positions"].clear())

    core.accept_change(resume_id, "pos-degree")

    resume = core.load_resume(resume_id).resume
    assert [s.id for s in resume.sections] == ["experience"]
    assert core.change_flags(resume_id) == []


def test_a_rewording_alone_is_not_flagged(core, resume_id):
    core.reword_highlight(resume_id, "hl-triage-bot", "Built a triage bot that cut response time by 40%")

    assert core.change_flags(resume_id) == []


def test_accepting_over_a_rewording_asks_first(core, resume_id, edit_record):
    core.reword_highlight(resume_id, "hl-triage-bot", "Built a triage bot that cut response time by 40%")
    edit_record(lambda r: highlight(r, "hl-triage-bot").update(text=TRIAGE_BOT_V2))
    [flag] = core.change_flags(resume_id)
    assert flag.reworded

    with pytest.raises(CoreError, match="reworded"):
        core.accept_change(resume_id, "hl-triage-bot")
    position = core.load_resume(resume_id).resume.find_position("pos-northwind")
    assert position.highlights[0].text == "Built a triage bot that cut response time by 40%"

    core.accept_change(resume_id, "hl-triage-bot", discard_rewording=True)
    position = core.load_resume(resume_id).resume.find_position("pos-northwind")
    assert position.highlights[0].text == TRIAGE_BOT_V2
    assert core.change_flags(resume_id) == []


def test_accepting_an_item_that_is_not_flagged_is_refused(core, resume_id):
    with pytest.raises(CoreError, match="no change to accept"):
        core.accept_change(resume_id, "hl-triage-bot")


def test_no_resume_file_is_modified_unless_a_change_is_accepted(core, resume_id, edit_record, data_dir):
    path = data_dir / "resumes" / f"{resume_id}.json"
    before = path.read_bytes()

    def change_and_delete(r):
        highlight(r, "hl-triage-bot").update(text=TRIAGE_BOT_V2)
        r["sections"][1]["positions"].clear()
    edit_record(change_and_delete)
    core.change_flags(resume_id)
    core.load_resume(resume_id)
    core.list_resumes()
    core.generate_docx(resume_id)

    assert path.read_bytes() == before



def test_removing_a_deleted_item_that_was_reworded_asks_first(core, resume_id, edit_record):
    core.reword_highlight(resume_id, "hl-triage-bot", "Built a triage bot that cut response time by 40%")
    edit_record(lambda r: r["sections"][0]["positions"][0]["highlights"].pop(0))
    [flag] = core.change_flags(resume_id)
    assert flag.status == "deleted" and flag.reworded

    with pytest.raises(CoreError, match="reworded"):
        core.accept_change(resume_id, "hl-triage-bot")
    core.accept_change(resume_id, "hl-triage-bot", discard_rewording=True)

    position = core.load_resume(resume_id).resume.find_position("pos-northwind")
    assert [h.id for h in position.highlights] == ["hl-reports"]


def test_removing_a_deleted_section_keeps_positions_that_moved_elsewhere(core, resume_id, edit_record):
    def merge_education_into_experience(r):
        education = r["sections"].pop(1)
        r["sections"][0]["positions"] += education["positions"]

    edit_record(merge_education_into_experience)
    assert [(f.item_id, f.status) for f in core.change_flags(resume_id)] == [("education", "deleted")]

    core.accept_change(resume_id, "education")

    resume = core.load_resume(resume_id).resume
    assert [(s.id, [p.id for p in s.positions]) for s in resume.sections] == [
        ("experience", ["pos-northwind", "pos-degree"])
    ]
    assert core.change_flags(resume_id) == []


def test_removing_a_deleted_skill_group_keeps_skills_that_moved_elsewhere(core, resume_id, edit_record):
    def regroup(r):
        r["skill_groups"] = [{"id": "sg-tools", "name": "Tools", "skills": r["skill_groups"][0]["skills"]}]

    edit_record(regroup)
    core.accept_change(resume_id, "sg-languages")

    resume = core.load_resume(resume_id).resume
    assert [(g.id, g.name, [k.id for k in g.skills]) for g in resume.skill_groups] == [("sg-tools", "Tools", ["sk-python"])]


def test_ticking_a_highlight_that_moved_to_another_position_moves_its_copy(core, resume_id, edit_record):
    core.reword_highlight(resume_id, "hl-reports", "Automated weekly reports in Python")

    def move_reports_to_degree(r):
        moved = r["sections"][0]["positions"][0]["highlights"].pop(1)
        r["sections"][1]["positions"][0]["highlights"].append(moved)

    edit_record(move_reports_to_degree)
    core.set_highlight_included(resume_id, "hl-reports", True)

    resume = core.load_resume(resume_id).resume
    assert [h.id for h in resume.find_position("pos-northwind").highlights] == ["hl-triage-bot"]
    assert [h.text for h in resume.find_position("pos-degree").highlights] == ["Automated weekly reports in Python"]


def test_the_resumes_list_counts_each_resumes_open_change_flags(core, resume_id, edit_record, data_dir):
    untouched = core.create_resume("General")
    (data_dir / "resumes" / "broken.json").write_text("{ broken", encoding="utf-8")
    edit_record(lambda r: highlight(r, "hl-triage-bot").update(text=TRIAGE_BOT_V2))
    edit_record(lambda r: r["sections"][1]["positions"].clear())

    assert core.open_change_flag_counts() == {resume_id: 2, untouched: 0}

    core.accept_change(resume_id, "pos-degree")
    assert core.open_change_flag_counts()[resume_id] == 1


def test_no_change_flags_are_counted_while_the_career_record_has_problems(core, resume_id, write_record):
    write_record("{ not json")

    assert core.open_change_flag_counts() == {}
