"""The demo's sample AI: prepared answers for the original sample data, and only for that."""

import json
import re

import pytest

from resumebuilder.core import CoreError, PositionFields
from resumebuilder.sample_ai import ANSWERS, SampleAI, prepared_answers

RESUME = "tidewater-junior-data-engineer"
ONLY_ORIGINAL = "The demo only has sample answers for the original text"


@pytest.fixture
def demo(copies):
    """A visitor's untouched copy of the sample data."""
    return copies.create().core


def waiting(core):
    return {(s.kind, s.id) for s in core.match_suggestions(RESUME)}


def test_every_prepared_answer_refers_to_items_in_the_sample_data(demo):
    record = demo.load_career_record().record
    positions = {p.id for s in record.sections for p in s.positions}
    highlights = {h.id for s in record.sections for p in s.positions for h in p.highlights}
    skills = {s.id for g in record.skill_groups for s in g.skills}
    answers = json.loads(ANSWERS.read_text(encoding="utf-8"))

    for kind, ids in (("positions", positions), ("highlights", highlights), ("skills", skills)):
        prepared = [item["id"] for item in answers["match"][kind]]
        assert prepared and set(prepared) <= ids and len(set(prepared)) == len(prepared)
        assert all(item["reason"].strip() for item in answers["match"][kind])
    # Any Highlight can be ticked, so any of them can be asked about.
    assert set(answers["rewordings"]) == highlights


def test_match_suggests_items_for_the_sample_resume_to_accept_or_reject(demo):
    demo.match(RESUME)

    assert {("position", "pos-quillfield"), ("highlight", "hl-assets"), ("skill", "sk-postgresql")} <= waiting(demo)
    assert ("highlight", "hl-reports") not in waiting(demo)  # already on the Resume

    demo.accept_suggestion(RESUME, "hl-assets")
    demo.reject_suggestion(RESUME, "sk-postgresql")

    resume = demo.load_resume(RESUME).resume
    assert resume.find_highlight("hl-assets")
    assert "sk-postgresql" not in {s.id for g in resume.skill_groups for s in g.skills}
    assert not {("highlight", "hl-assets"), ("skill", "sk-postgresql")} & waiting(demo)


def test_reword_has_a_new_wording_for_every_highlight_adding_and_dropping_no_numbers(demo):
    record = demo.load_career_record().record
    for position in [p for s in record.sections for p in s.positions]:
        demo.set_position_included(RESUME, position.id, True)
        for highlight in position.highlights:
            demo.set_highlight_included(RESUME, highlight.id, True)

    for highlight in [h for s in record.sections for p in s.positions for h in p.highlights]:
        suggestion = demo.suggest_rewording(RESUME, highlight.id)

        assert suggestion.suggested_text != highlight.text
        assert suggestion.new_numbers == []
        assert set(re.findall(r"[\d,]+\d|\d", suggestion.suggested_text)) == set(re.findall(r"[\d,]+\d|\d", highlight.text))


def test_a_rewording_can_be_accepted_or_rejected(demo):
    before = demo.load_resume(RESUME).resume.find_highlight("hl-duplicates").text
    accepted = demo.suggest_rewording(RESUME, "hl-reports").suggested_text
    demo.suggest_rewording(RESUME, "hl-duplicates")

    demo.accept_rewording(RESUME, "hl-reports")
    demo.reject_rewording(RESUME, "hl-duplicates")

    resume = demo.load_resume(RESUME).resume
    assert resume.find_highlight("hl-reports").text == accepted
    assert resume.find_highlight("hl-duplicates").text == before
    assert demo.rewording_suggestions(RESUME) == {}


def test_the_job_posting_sent_back_by_a_browser_unchanged_is_still_the_original(demo):
    posting = demo.load_resume(RESUME).resume.job_posting
    demo.set_job_posting(RESUME, posting.replace("\n", "\r\n") + "\r\n")  # as a form sends a text box

    assert demo.match(RESUME)
    assert demo.suggest_rewording(RESUME, "hl-reports")


def test_a_changed_job_posting_has_no_sample_answers(demo):
    posting = demo.load_resume(RESUME).resume.job_posting
    demo.set_job_posting(RESUME, posting.replace("Python", "Java"))

    with pytest.raises(CoreError, match=ONLY_ORIGINAL):
        demo.match(RESUME)
    with pytest.raises(CoreError, match=ONLY_ORIGINAL):
        demo.suggest_rewording(RESUME, "hl-reports")
    assert waiting(demo) == set() and demo.rewording_suggestions(RESUME) == {}


def retitle_a_position(core):
    core.edit_position(
        "pos-quillfield", PositionFields(title="Head of IT", organization="Quillfield Credit Union", start="2020-07", end="2023-02")
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda core: core.edit_highlight("hl-assets", "Something else entirely"),
        lambda core: core.delete_highlight("hl-assets"),
        lambda core: core.rename_skill("sk-pandas", "Polars"),
        retitle_a_position,
    ],
)
def test_match_has_no_sample_answer_once_something_it_suggests_has_changed(demo, change):
    change(demo)

    with pytest.raises(CoreError, match=ONLY_ORIGINAL):
        demo.match(RESUME)
    assert waiting(demo) == set()


@pytest.mark.parametrize(
    ("change", "gone"),
    [
        (lambda core: core.edit_highlight("hl-assets", "Something else entirely"), ("highlight", "hl-assets")),
        (lambda core: core.rename_skill("sk-pandas", "Polars"), ("skill", "sk-pandas")),
        (retitle_a_position, ("position", "pos-quillfield")),
    ],
)
def test_a_waiting_suggestion_goes_when_what_it_was_written_for_changes(demo, change, gone):
    demo.match(RESUME)
    before = waiting(demo)

    change(demo)

    assert gone in before and waiting(demo) == before - {gone}


def test_saving_new_wording_back_drops_other_resumes_waiting_suggestion_for_it(demo):
    other = demo.create_resume("Same posting", demo.load_resume(RESUME).resume.job_posting)
    demo.match(other)
    demo.reword_highlight(RESUME, "hl-reports", "Something else entirely")

    demo.save_highlight_back(RESUME, "hl-reports")

    ids = {s.id for s in demo.match_suggestions(other)}
    assert "hl-reports" not in ids and "hl-duplicates" in ids


def test_match_still_answers_after_a_change_to_something_it_does_not_suggest(demo):
    demo.edit_highlight("hl-stock", "Something else entirely")
    demo.add_highlight("pos-northwind", "Something new")

    assert demo.match(RESUME)


def test_reword_has_no_sample_answer_for_changed_wording(demo):
    demo.reword_highlight(RESUME, "hl-reports", "Replaced 9 hours a week of spreadsheet work")

    with pytest.raises(CoreError, match=ONLY_ORIGINAL):
        demo.suggest_rewording(RESUME, "hl-reports")


def test_the_sample_import_only_says_what_its_text_says():
    sample = prepared_answers()["import"]
    reply = SampleAI().extract_career_record(sample["text"])

    contact = [reply["contact"][f] for f in ("name", "email", "phone", "location")]
    positions = [p for s in reply["sections"] for p in s["positions"]]
    said = contact + [s["name"] for s in reply["sections"]]
    said += [text for p in positions for text in (p["organization"], p["title"], *p["highlights"])]
    said += [text for g in reply["skill_groups"] for text in (g["name"], *g["skills"])]
    assert positions and [text for text in said if text not in sample["text"]] == []


def test_import_has_no_sample_answer_for_any_other_text(demo):
    with pytest.raises(CoreError, match=ONLY_ORIGINAL):
        demo.import_text("My real resume")
    assert demo.load_import_draft() is None


def test_the_sample_import_waits_as_a_draft_then_adds_to_the_career_record(demo):
    before = demo.load_career_record().record
    demo.edit_contact("Jordan A.", "", "555-0142", "Springfield", [])

    demo.import_text(prepared_answers()["import"]["text"])

    assert demo.load_career_record().record.sections == before.sections  # nothing is added until it's accepted
    # Something the visitor adds meanwhile takes an ID the draft was going to use.
    demo.add_position(
        "experience", PositionFields(title="Typed in by hand", organization="Springfield Library", start="2021", end="2021")
    )
    demo.accept_import()

    after = demo.load_career_record().record
    names = {s.name: [p.title for p in s.positions] for s in after.sections}
    assert names["Volunteering"] == ["Computer Club Helper"]
    assert set(names["Education"]) == {"Data Analysis with SQL", "A.S. Computer Science"}
    assert "Typed in by hand" in names["Experience"] and len(names["Experience"]) == 4
    assert "Linux" in {s.name for g in after.skill_groups if g.name == "Tools" for s in g.skills}
    # What's already filled in stays; only the gap is filled.
    assert after.contact.name == "Jordan A." and after.contact.email == "jordan.avery@example.com"
    assert after.summary == before.summary
    assert demo.load_import_draft() is None


def test_discarding_the_sample_import_adds_nothing(demo):
    before = demo.load_career_record().record
    demo.import_text(prepared_answers()["import"]["text"])

    demo.discard_import()

    assert demo.load_career_record().record == before and demo.load_import_draft() is None


def test_accepting_the_sample_import_twice_adds_it_once(demo):
    for _ in range(2):
        demo.import_text(prepared_answers()["import"]["text"])
        demo.accept_import()

    sections = demo.load_career_record().record.sections
    assert [len(s.positions) for s in sections if s.name in ("Volunteering", "Education")] == [2, 1]
